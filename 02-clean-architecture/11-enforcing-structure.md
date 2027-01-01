# 構造を検査で守る

## この資料で分かること

- 依存規則と飛ばし禁止を、何が、どの段階で止めるか
- go-arch-lint と depguard の設定の読み方と、2つに分かれている理由
- 検査が止めない抜け道と、その見つけ方
- 実際に違反を書いて確かめた結果

先に読む資料: [層とパッケージ](02-layers-and-packages.md)、[要求を追って、全層を通して読む](10-follow-a-request.md)

## なぜ、検査が要るのか

層の決まりは、文書に書いただけでは少しずつ崩れます。急いでいるときに `import` を1行足すのは簡単で、動作も変わらないので、気付く機会がありません。

ca-chat-app には、もう1つの事情があります。コードの多くを AI が書きます。仮説は、「ハンドラーがユースケースを飛ばして保管の部品を直接呼ぶ」ことを、AI が最も取りやすい近道だと見ています。そこで、違反を**構文やビルドのエラーに近い形**で知らせることを求めました([ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「背景」)。

守り手は4つあります。

```mermaid
flowchart TD
  A["コンパイラー<br>循環する import と<br>型の食い違い"] --> B["構造の検査<br>go-arch-lint と<br>depguard"]
  B --> C["自動テスト<br>振る舞い"]
  C --> D["レビュー<br>残りのすべて"]
```

上にあるものほど早く、確実に止めます。下へ行くほど、人が気付けるかどうかに頼ります。**できるだけ上で止められるように、パッケージや型の分け方を選ぶ**のが、ここまでに見てきた設計の方針です(解釈)。

## コンパイラーが止めるもの

道具を足さなくても、Go の言語だけで守れることがあります。

| 止めること | 仕組み | 例 |
|---|---|---|
| 内側が外側を `import` する(一部) | 循環する `import` はコンパイルできない | `domain` が `outport` を `import` する |
| 検証していない値を渡す | ほかのパッケージから、公開しない項目に書けない | [Body](03-domain.md#検証を通った値だけを型にする) |
| 変数を混ぜた SQL を発行する | 公開しない型の引数には、定数しか渡せない | [sqldb の statement](07-outbound-adapter-pgstore.md#sql-を発行する口-sqldb) |
| ポートの操作を実装し忘れる | `var _ outport.Delivery = (*Registry)(nil)` の確認の行 | すべてのアダプターとユースケース |

1行目に「一部」と書いたのは、循環にならない違反は通るからです。たとえば `httpapi` が `outport` を `import` しても、`outport` は `httpapi` を知らないので、循環しません。飛ばし禁止は、コンパイラーには見えません。

## go-arch-lint: パッケージの間の依存

go-arch-lint は、パッケージの間の依存が、設定に書いた許可の範囲に収まっているかを調べる道具です。設定は3つの部分に分かれます。

**1. パッケージを、部品に割り当てる。**

[server/.go-arch-lint.yml の components](../../../../ca-chat-app/blob/v0.1.0/server/.go-arch-lint.yml#L11-L28)

```yaml
components:
  domain:      { in: internal/domain/** }
  inport:      { in: internal/inport/** }
  # …(略)
  httpapi:     { in: internal/adapter/httpapi/** }
  # 口(sqldb)は、下位のパッケージであるが、別の部品とする。「/**」を付けない。
  pgstore:     { in: internal/adapter/pgstore }
  sqldb:       { in: internal/adapter/pgstore/sqldb/** }
  memdelivery: { in: internal/adapter/memdelivery/** }
  secrethash:  { in: internal/adapter/secrethash/** }
  # …(略)
  app:         { in: internal/app/** }
  main:        { in: cmd/server/** }
  apptest:     { in: internal/apptest/** }
```

ここに書かれていないパッケージは、置いただけで違反になります。`util` のような、層に属さないパッケージを作れないのは、このためです。

`pgstore` と `sqldb` を別の部品にしている点にも注目してください。1つのアダプターの中でも、`database/sql` に触れられる範囲を狭めるために分けています。

**2. 外部のライブラリに、名前を付ける。**

[server/.go-arch-lint.yml の vendors](../../../../ca-chat-app/blob/v0.1.0/server/.go-arch-lint.yml#L29-L34)

```yaml
# 外部の依存物。「/**」は、根のパッケージに当たらないため、根と、その下を、並べて書く。
vendors:
  websocket: { in: [github.com/coder/websocket, github.com/coder/websocket/**] }
  pgx:       { in: [github.com/jackc/pgx/v5, github.com/jackc/pgx/v5/**] }
  # golang.org/x/crypto のうち、使えるのは、argon2 だけである(ADR-0009)。
  argon2:    { in: [golang.org/x/crypto/argon2, golang.org/x/crypto/argon2/**] }
```

`golang.org/x/crypto` のうち、`argon2` だけを許しています。同じモジュールのほかのパッケージを使いたくなったら、設定を変えることになり、その時点で気付けます。

**3. 許す相手を書く。** `deps` の部分は、[層とパッケージ](02-layers-and-packages.md#規則は設定ファイルに書いてある)で見ました。ADR-0001 の層の表と、ほぼ同じ形をしています。設定と決定を見比べやすいことが、この道具を選んだ理由の1つです(ADR-0006「理由」)。

### 3種類の検査

動かすと、何を調べたかが表示されます。

```text
linters:
   On | Base: component imports
   On | Advanced: vendor imports
   On | Advanced: method calls and dependency injections
```

1つ目はパッケージどうしの `import`、2つ目は外部のライブラリです。3つ目は少し変わっていて、`import` ではなく、**関数に渡す値の型**を見ます。

組み立ての `app` は、多くの層を `import` できます。そのため、`import` を見るだけでは、`app` がおかしなつなぎ方をしても分かりません。3つ目の検査は、渡す値の型が属する部品を、受け取る側の部品が知ってよいかを調べます。公式の文書では deepScan と呼ばれ、設定の版が3以降なら、初めから有効です([go-arch-lint の設定の文書](https://github.com/fe3dback/go-arch-lint/blob/v1.19.3/docs/syntax/README.md)。2027-01-02 に確認)。

[組み立ての資料](09-composition-root.md#appnew-部品をつなぐ)で、アダプターを `outport.Delivery` などの型の変数で受けていました。これを省いて、作った値を直接渡してみます。

<!-- 引用ではない -->
```go
// 説明のために書き換えた例です。
Logout: usecase.NewLogout(cfg.Sessions, memdelivery.New(), log, now),
```

```text
Dependency memdelivery -\-> usecase not allowed
  ├─ memdelivery memdelivery.Registry in /internal/adapter/memdelivery/memdelivery.go:17
  └─ usecase NewLogout in /internal/usecase/logout.go:22
```

コンパイルは通ります。`NewLogout` の引数は `outport.Delivery` なので、動きも正しいはずです。それでも止まるのは、`memdelivery` の型の値が、`usecase` の関数に直接渡っているからです。出力ポートの型の変数で受けてから渡すと、通ります。

この検査が見ているのは書き方で、依存の向きの誤りとは限りません。観察記録の [O-16](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-16) は、正しい依存なのに、書き方のために止められて直した記録です。

## depguard: 標準ライブラリの制限

go-arch-lint は、標準ライブラリの制限を書けません。そこで、golangci-lint に含まれる depguard で補います。

[server/.golangci.yml の net-http](../../../../ca-chat-app/blob/v0.1.0/server/.golangci.yml#L13-L24)

```yaml
        # net/http と、その下を import できるのは、ハンドラーと、組み立て(app、cmd/server、apptest)だけである
        # (ADR-0001「決定」の「使える依存物」)。テストのファイルも、同じ規則に従う。
        net-http:
          list-mode: lax
          files:
            - "!**/internal/adapter/httpapi/**"
            - "!**/internal/app/**"
            - "!**/cmd/server/**"
            - "!**/internal/apptest/**"
          deny:
            - pkg: net/http
              desc: net/http と、その下を使えるのは、ハンドラーと、組み立てだけである(ADR-0001)
```

`files` の `!` は「このファイルを除く」という意味です。`list-mode: lax` は「禁じたもの以外は許す」という動きを選びます([depguard の README](https://github.com/OpenPeeDeeP/depguard/blob/v2/README.md)。2027-01-02 に確認)。つまり、**挙げた4か所を除くすべてのファイルで、`net/http` を禁じる**と読みます。`desc` は、止めたときに表示する理由です。

`net/http` がユースケースに入ると、状態コードや要求の型が、手順の中に現れ始めます。禁じているのは、その入り口です(解釈)。

### なぜ、1つの道具で済ませないのか

depguard だけでも、層の規則は書けます。しかし、設定がファイルの範囲ごとの「禁止の一覧」になり、層の表との対応が読み取りにくくなります(ADR-0006「検討した代替案」)。

分けた代償もあります。層やアダプターを加えるときは、両方の設定を見直さなければなりません。

## 違反を書いて、確かめる

検査は、動いているかどうかが見た目では分かりません。設定を書き間違えて何も調べていなくても、「違反なし」と表示されることがあります(解釈)。ca-chat-app は、規則ごとに一時的な違反を書き、検査が失敗することを1度確かめています(ADR-0006「検出の確認」)。

この資料でも、`v0.1.0` の写しに違反を1つずつ書いて、動かしました(2027-01-02)。どれもコンパイルは通ります。

| 書いた違反 | go-arch-lint | golangci-lint |
|---|---|---|
| `httpapi` が `outport` を `import` する | **止める** | 通る |
| `domain` が `argon2` を `import` する | **止める** | 通る |
| どの層にも割り当てていない `internal/util` を作る | **止める** | 通る |
| `app` が `memdelivery.New()` を `NewLogout` に直接渡す | **止める** | 通る |
| `usecase` が `net/http` を `import` する | 通る | **止める** |
| `pgstore` が、`sqldb` を通さずに `database/sql` を `import` する | 通る | **止める** |

どの行も、止めるのは片方だけです。2つの道具が、互いの穴を埋めています。

1行目の表示は、次のとおりです。どのファイルの何行目が、どの部品に触れているかが分かります。

```text
Component httpapi shouldn't depend on github.com/AkinoriS83/ca-chat-app/server/internal/outport
in /app/internal/adapter/httpapi/bypass.go:3
```

## 検査が止めない抜け道

次の4つは、go-arch-lint も golangci-lint も止めませんでした(同じ日に、同じ方法で確認)。

| 書いたこと | 何に反するか |
|---|---|
| `httpapi` の中に自分でインターフェイスを定義し、`app` がそこへ保管の部品を渡す | 飛ばし禁止 |
| `memlimit` が `outport.EventLog` を受け取り、ユースケースの代わりに記録する | 飛ばし禁止 |
| `pgstore` が、保管した値を戻すのに `RestoreBody` ではなく `NewBody` を使う | 出力側が、規則による判定をしない決まり |
| `app` が、`Logout` にだけ別の `memdelivery` を、変数で受けてから渡す | つなぎ方の誤り |

1つ目を詳しく見ます。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
package httpapi

type SessionCleaner interface {
	DeleteExpiredSessions(ctx context.Context, now time.Time) error
}

func (h *Handler) cleanup(w http.ResponseWriter, r *http.Request) {
	if err := h.cfg.Cleaner.DeleteExpiredSessions(r.Context(), time.Now()); err != nil {
		// …
	}
}
```

`app` で `Cleaner: cfg.Sessions` と書けば、つながります。`httpapi` は `outport` を `import` していません。Go のインターフェイスは、メソッドの形が合えば満たされるので、`import` に何も現れないのです。ハンドラーは、ユースケースを通らずにデータベースへ到達しました。

この状態で、検査も、既にあるすべてのテストも通りました。

### 型が、抜け道を狭くしている

ただし、この抜け道はどの操作にも使えるわけではありません。`outport.MessageStore` の `History` を同じ方法で呼ぼうとすると、インターフェイスに `domain.ConversationID` と書く必要があります。`httpapi` は `domain` を `import` できないので、そこで止まります。

`pgstore` が実装する29の操作のうち、引数にも結果にもドメインの型がないものは、期限を過ぎたものを消す4つだけです。出力ポートがドメインの型をそのまま使うことが、思わぬ防壁になっています(解釈)。

入力ポートのメソッドに[必ず `inport` の型を含める](04-ports.md#空の入力にも型がある)のも、同じ考え方です。型の名前を書かせれば、`import` に現れ、検査が見つけられます。

## レビューで確かめること

検査で止められないことは、ADR-0001「帰結」に一覧があります。レビューで探すときの手掛かりと並べます(手掛かりは解釈)。

| 確かめること | 探す場所 |
|---|---|
| ハンドラーが自分でインターフェイスを定義していない | `httpapi`、`schedule` の `interface` という語 |
| 出力側のアダプターが、自分が実装しない出力ポートを受け取っていない | アダプターの構造体の項目と `New` の引数 |
| 出力側のアダプターが、ドメインの検証の関数を呼んでいない | アダプターの中の `domain.New…`、`domain.Parse…` |
| ハンドラーが作る拒否が、2種類に限られている | `h.reject(` の引数 |
| ユースケースが、ドメインのエラーをそのまま返していない | `Execute` の中の `return err` |
| 組み立てに、つなぐほかの処理がない | `app.go`、`main.go` の `if` と `for` |
| 出力ポートの約束を変えたら、アダプターのテストも変えている | `outport.go` の差分 |

数が限られていて、探す場所も決まっています。検査を足す意味は、**人が見るべき範囲をここまで狭められること**にもあります(解釈)。

## いつ動くか

- 手元では、`make check` の初めのほうで動きます。サーバーの検査だけなら `make server-lint` です。コミットの時には動きません。
- プルリクエストでは、同じ手順が GitHub の上で動きます。通らなければ、`main` にマージできない設定です(ADR-0006「決定」)。

検査を通すために、設定を緩めたり、検査を止める注記を理由なく書いたりすることは、禁じられています。

詳しくは、[静的な検査](../06-quality-and-tools/02-static-analysis.md)と [Make と GitHub Actions](../06-quality-and-tools/04-make-and-ci.md) で扱います。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| サーバーの構造の検査を、depguard だけで行う | 層の表との対応が、読み取りにくい | ADR-0006「検討した代替案」 |
| 構造の検査を、Go のテストとして自分で書く | 検査そのものの誤りを、自分で負う | 同上 |
| 入力ポートと出力ポートを、1つのパッケージにする | ハンドラーが出力ポートの名前を書けて、飛ばしを見つけられない | [ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「検討した代替案」 |
| ハンドラーにもドメインの型を見せ、規則の呼び出しだけを禁じる | 型の参照と呼び出しを、`import` の検査では見分けられない | 同上 |

後の2行は、検査の都合がパッケージの分け方を決めた例です。

## つまずきやすい点

- **テストのファイルにも、同じ規則が当たる。** `usecase` のテストで `pgstore` を使うことはできません。また、`package usecase_test` のような外部のテストのパッケージは、自分自身への依存として止められます。テストは、対象と同じパッケージに書きます。
- **検査に通ることは、正しいことではない。** 上の4つの抜け道は、どれも検査を通ります。
- **新しいパッケージは、設定に書くまで違反になる。** 中身が正しくても止まります。壊れているのではなく、どの層かを決めるよう促しているのです。
- **設定で許していることと、ADR で許していることは、同じではない。** ADR-0001 は組み立てに「すべて」を許していますが、設定は必要なものだけを挙げています。たとえば `app` は `inport` を `import` できません。

## 確認問題

**問1.** `usecase` で `log/slog` を `import` して、直接ログを書きました。2つの検査のどちらが止めますか。

<details>
<summary>答え</summary>

どちらも止めません。`log/slog` は標準ライブラリなので、go-arch-lint の対象ではありません。depguard の設定が禁じているのは、`net/http`、`net/smtp`、`database/sql` だけです。

記録は `outport.EventLog` を通す、という決まりには合いません。レビューで見つけます。よく起こるようなら、depguard に規則を足すことを考えます。

</details>

**問2.** `httpapi` に新しいライブラリを使いたくなり、`canUse` に足しました。検査は通りました。ca-chat-app では、これで十分ですか。

<details>
<summary>答え</summary>

十分ではありません。依存物を加えるときは、実装の前に ADR で選びます([CLAUDE.md](../../../../ca-chat-app/blob/v0.1.0/CLAUDE.md)「技術要素は、仕様から後で、ADRに記録して決める」)。

検査の設定は、決めたことを書く場所で、決める場所ではありません。設定を変えれば何でも通せるので、設定の差分はレビューで必ず見ます(解釈)。

</details>

**問3.** 「`httpapi` に自分のインターフェイスを定義する」抜け道を、機械的に止める方法を考えてください。

<details>
<summary>答え</summary>

決まった答えはありません。例を挙げます(解釈)。

- `httpapi` と `schedule` のファイルに `interface {` という語があれば失敗する、小さなスクリプトを足す。単純ですが、正当な使い方も止めます
- 出力ポートのすべての操作に、ドメインか出力ポートの型を含める。`inport` と同じ決まりを `outport` にも当てる方法です

どちらにも手間がかかります。ca-chat-app は、レビューで確かめることを選んでいます。

</details>

## 次に読む資料

[層ごとのテスト](12-testing-by-layer.md)

# 層とパッケージ

## この資料で分かること

- ca-chat-app の7つの層と、Go のパッケージの対応
- どのパッケージが、何を `import` してよいか
- 1通のメッセージが通る道で、呼び出しの向きと依存の向きがどう違うか
- なぜこの分け方にしたか、何を採らなかったか

先に読む資料: [Clean Architecture の考え方](01-concepts.md)

## 7つの層

Go では、1つのディレクトリが1つのパッケージになります。ca-chat-app は、層をパッケージに対応させました。層の決まりは [ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「決定」にあります。

| 層 | パッケージ | 置くもの | 詳しい資料 |
|---|---|---|---|
| ドメイン | [domain](../../../../ca-chat-app/tree/v0.1.0/server/internal/domain) | 利用者、会話、メッセージと、それらが常に満たす規則 | `02-clean-architecture/03-domain.md` |
| 入力ポート | [inport](../../../../ca-chat-app/tree/v0.1.0/server/internal/inport) | 外側がユースケースを呼ぶためのインターフェイス、受け渡すデータ構造、拒否の理由 | `02-clean-architecture/04-ports.md` |
| 出力ポート | [outport](../../../../ca-chat-app/tree/v0.1.0/server/internal/outport) | ユースケースが外側に求めるインターフェイス(保管、配信など) | 同上 |
| ユースケース | [usecase](../../../../ca-chat-app/tree/v0.1.0/server/internal/usecase) | 操作ごとの手順 | `02-clean-architecture/05-usecase.md` |
| アダプター(入力側) | [httpapi](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/httpapi)、[schedule](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/schedule) | 入力ポートを呼ぶ部品。HTTP の要求を受けるものと、時間で動くもの | `02-clean-architecture/06-inbound-adapters.md` |
| アダプター(出力側) | [pgstore](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/pgstore)、[memdelivery](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/memdelivery)、[memlimit](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/memlimit)、[secrethash](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/secrethash)、[smtpnotice](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/smtpnotice)、[eventlog](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/eventlog) | 出力ポートの実装。保管、配信、計数、秘密の計算、メール、記録 | `02-clean-architecture/07-outbound-adapter-pgstore.md`、`02-clean-architecture/08-outbound-adapters-others.md` |
| 組み立て | [app](../../../../ca-chat-app/tree/v0.1.0/server/internal/app)、[cmd/server](../../../../ca-chat-app/tree/v0.1.0/server/cmd/server)、[apptest](../../../../ca-chat-app/tree/v0.1.0/server/internal/apptest) | 部品を作ってつなぎ、起動する。`apptest` はテストだけを置く | `02-clean-architecture/09-composition-root.md` |

この7つに属さないパッケージは置きません。`util` や `common` のような、どこからでも使えるパッケージもありません。

### 記事の4つの円との対応

[前の資料で引いた記事](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)は、円を4つ描いています。ただし、数は4つに決まっていないとも書いています(2027-01-01 に確認)。対応は次のように読めます(解釈)。

| 記事の円 | ca-chat-app |
|---|---|
| Entities | ドメイン |
| Use Cases | ユースケース、入力ポート、出力ポート。記事の図も、2つのポートをユースケースと同じ色で描いている |
| Interface Adapters | アダプター(入力側、出力側) |
| Frameworks & Drivers | 自分では書かない。Go の `net/http`、PostgreSQL のドライバー、WebSocket のライブラリなど |
| (記事の円にはない) | 組み立て。ADR-0001 は「最も外側の層としての扱い」としている |

## import してよい相手

矢印は「左が右を `import` してよい」ことを表します。

```mermaid
flowchart LR
  IA["入力側<br>アダプター<br>httpapi、schedule"] --> IP["入力ポート<br>inport"]
  UC["ユースケース<br>usecase"] --> IP
  UC --> OP["出力ポート<br>outport"]
  UC --> DM["ドメイン<br>domain"]
  OP --> DM
  OA["出力側<br>アダプター<br>pgstore など6つ"] --> OP
  OA --> DM
```

図から読み取ってほしいことが4つあります。

- **ドメインと入力ポートは、何も `import` しない。** 最も変わりにくい場所です。
- **入力側のアダプターは、入力ポートしか知らない。** ユースケースの型も、ドメインの型も見えません。
- **出力側のアダプターは、出力ポートとドメインを知っている。** 入力側とは扱いが違います。理由は後で説明します。
- **アダプターどうしをつなぐ矢印がない。** 飛ばし禁止が、ここに現れています。

組み立ては図から省きました。すべての層を `import` してよい、ただ1つの層です。

### 規則は、設定ファイルに書いてある

この図は、文書だけの約束ではありません。go-arch-lint という道具の設定に、パッケージごとの許可として書かれています。違反すると検査が失敗します。

[server/.go-arch-lint.yml の deps](../../../../ca-chat-app/blob/v0.1.0/server/.go-arch-lint.yml#L35-L53)

```yaml
deps:
  # domain と inport は、何も import しない(挙げない)。
  outport:     { mayDependOn: [domain] }
  usecase:     { mayDependOn: [domain, inport, outport] }
  httpapi:     { mayDependOn: [inport], canUse: [websocket] }
  pgstore:     { mayDependOn: [outport, domain, sqldb] }
  sqldb:       { canUse: [pgx] }
  memdelivery: { mayDependOn: [outport, domain] }
  secrethash:  { mayDependOn: [outport, domain], canUse: [argon2] }
  # …(略)
  schedule:    { mayDependOn: [inport] }
  # 組み立ては、import してよいものを、列挙する。問い合わせを発行する口(sqldb)を、どれにも許さない。
  app:         { mayDependOn: [outport, usecase, httpapi, memdelivery, secrethash, memlimit, eventlog, schedule] }
  main:        { mayDependOn: [app, pgstore, smtpnotice] }
  # …(略)
  apptest:     { mayDependOn: [app, pgstore, outport, domain], canUse: [websocket] }
```

`mayDependOn` が `import` してよいパッケージ、`canUse` が使ってよい外部のライブラリです。たとえば WebSocket のライブラリを使えるのは `httpapi` と `apptest` だけです。

ADR-0001 は組み立てに「すべて」を許していますが、設定では必要なものだけを挙げています。`app` は `pgstore` を `import` できません。保管先は、起動点の `cmd/server` が作って渡します。

標準ライブラリにも制限があります。こちらは golangci-lint の depguard という検査に書かれています([server/.golangci.yml](../../../../ca-chat-app/blob/v0.1.0/server/.golangci.yml#L10-L40))。

| 標準ライブラリ | 使えるパッケージ |
|---|---|
| `net/http` | `httpapi`、`app`、`cmd/server`、`apptest` |
| `net/smtp` | `smtpnotice` |
| `database/sql` | `pgstore` の中の `sqldb` |

検査の仕組みと、検査をすり抜ける書き方は、`02-clean-architecture/11-enforcing-structure.md` で扱います。

## 呼び出しの向きと、依存の向き

アリスがボブにメッセージを送り、ボブの画面に届くまでを追います。

```mermaid
sequenceDiagram
  participant A as アリスのブラウザ
  participant H as httpapi
  participant U as usecase
  participant P as pgstore
  participant M as memdelivery
  participant B as ボブのブラウザ
  A->>H: POST /api/messages
  H->>U: SendMessage.Execute
  U->>P: Save
  P-->>U: 保管したメッセージ
  U->>M: Deliver(宛先、会話、メッセージ)
  M->>U: 包んだ口の Deliver
  U->>H: 接続の口の Deliver
  H-->>B: WebSocket で届ける
  U-->>H: 送信の完了
  H-->>A: 応答
```

`memdelivery` が持っている「口」は、端末へ届けるための小さなインターフェイスの値です。ボブが接続したときに登録されています。`httpapi` の口は届ける内容を待ち行列に入れるだけで、WebSocket への書き込みは別の goroutine(並行に動く処理)が行います。そのため、図の「WebSocket で届ける」と「送信の完了」の前後は決まっていません。また、図では省きましたが、アリスの端末にも同じ道で届きます。

サーバーの中の5回の呼び出しを、`import` と並べてみます。

| 呼び出し | 間にあるインターフェイス | 呼ぶ側は | 呼ばれる側は |
|---|---|---|---|
| `httpapi` → `usecase` | `inport.SendMessage` | 使う | 実装する |
| `usecase` → `pgstore` | `outport.MessageStore` | 使う | 実装する |
| `usecase` → `memdelivery` | `outport.Delivery` | 使う | 実装する |
| `memdelivery` → `usecase` | `outport.MessageSink` | 使う | 実装する |
| `usecase` → `httpapi` | `inport.DeliverySink` | 使う | 実装する |

どの行でも、呼ぶ側と呼ばれる側は互いを `import` していません。両方が、間にあるポートだけを `import` しています。呼び出しが内から外へ向かう行でも、`import` が外を向くことはありません。

### 端末へ届ける口が、2つある理由

表の下の2行は、同じ「届ける」ための口です。1つで済みそうですが、ca-chat-app は入力ポートと出力ポートに1つずつ置きました。

`httpapi` は出力ポートを `import` できません。`memdelivery` は入力ポートを `import` できません。両方を知っているのはユースケースだけです。そこで、ユースケースが間に入って包みます([ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md)「決定」)。

[usecase/subscribe.go の deliverySinkAdapter](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/subscribe.go#L53-L70)

```go
// deliverySinkAdapter は、ハンドラーの口を、出力ポートが定義する口に包む。
// ドメインの値を、端末へ渡すデータ構造に詰め替えて、ハンドラーの口へ渡す。
type deliverySinkAdapter struct {
	sink    inport.DeliverySink
	session domain.Session
	now     func() time.Time
}

// Deliver は、outport.MessageSink を実装する。届ける時点で、ログイン状態の期限を過ぎていれば、届けない(AUTH-26)。
func (a *deliverySinkAdapter) Deliver(conv domain.Conversation, msg domain.Message) {
	if a.session.ExpiredAt(a.now()) {
		return
	}
	a.sink.Deliver(inport.DeliveryOutput{
		Participants: [2]string{string(conv.Pair.Low()), string(conv.Pair.High())},
		Message:      toOutput(msg),
	})
}
```

詰め替えるだけではありません。届ける直前にログイン状態の期限を確かめています。AUTH-26 は、ログイン状態が無効になった端末には届けない、という仕様の項目です。「届けてよいか」の判断が、ほかの判断と同じユースケースに置かれています。

## なぜ、この分け方にしたか

出所は、すべて ADR-0001 の「理由」と「検討した代替案」です。

**入力ポートを、ユースケースと別のパッケージにした理由。** 入力ポートは何も `import` しません。そのため、ハンドラーの依存が入力ポートだけで止まります。ハンドラーのテストでは、ユースケースを偽の実装に替えられます。

**出力側にだけ、ドメインの型を見せる理由。** 保管の部品の仕事は、ドメインの値を保存し、読み出して再現することです。ドメインの型を見せなければ、同じ概念の写しを作って詰め替えることになります。ハンドラーには、ドメインの型を再現する仕事がありません。

| 採らなかった案 | 理由 |
|---|---|
| 入力ポートを置かず、ハンドラーがユースケースを `import` する | 依存が推移的に出力ポートとドメインに及び、ハンドラーがビジネスルールの全体に依存する |
| 入力ポートと出力ポートを、1つのパッケージにする | ハンドラーが出力ポートの名前を書けるので、飛ばしを `import` の検査で見つけられない |
| 出力ポートを、ユースケースと同じパッケージに置く | 出力側のアダプターが、手順の実装まで `import` することになる |
| すべての外側の層に、ドメインの型を見せる | ハンドラーが、ユースケースを通らずにドメインの規則を呼べてしまう |
| 機能ごとにパッケージを分け、その中で層を分ける | 決めた時点では機能が1つだった。増えた時点で、新しい ADR で判断するとした |

`import` の検査が見分けられるのは、パッケージの単位です。「何を検査したいか」がパッケージの分け方を決めています(解釈)。2行目の案がその例です。

## つまずきやすい点

- **in と out は、呼び出しの向き。** `inport` は外から中へ呼ばれる口、`outport` は中から外へ呼ぶ口です。`import` の向きは、どちらも外側からポートへ向かいます。
- **ca-chat-app の出力ポートは、記事の図の Output Port より広い。** 記事の図では、結果を画面に渡す相手(Presenter)が Output Port を実装します。ca-chat-app では、保管、配信、メールなど、ユースケースが外側に求めるインターフェイスをまとめて出力ポートと呼びます。操作の結果は、ふつうの戻り値で返します。
- **入力ポートの値は、ほとんどが文字列。** `inport` は `domain` を知らないので、本文も識別子も `string` で運びます。まだ検証していない値だからでもあります。検証して `domain` の型に変えるのは、ユースケースです。
- **`internal/` は、層を守る仕組みではない。** Go が止めるのは、`internal` の親ディレクトリの外からの `import` だけです([cmd/go「Internal packages」](https://pkg.go.dev/cmd/go#hdr-Internal_packages)。2027-01-01 に確認)。`server/` の中のパッケージどうしは自由に `import` できます。層を守っているのは go-arch-lint です。
- **`sqldb` は、層が増えたのではない。** `pgstore` の下位のパッケージで、同じアダプターの一部です。アダプターどうしの `import` は禁じられていますが、1つのアダプターの中の分割は許されています。

## 確認問題

**問1.** 出来事の記録を担う `eventlog` から `pgstore` を呼んで、記録をデータベースにも残したいと考えました。できますか。

<details>
<summary>答え</summary>

できません。出力側のアダプターが `import` してよいのは、`outport` と `domain` だけです。

記録の保管先を変えたいなら、`outport.EventLog` を実装する部品をデータベースの側に作り、どちらを使うかを組み立てで選びます。ユースケースは `outport.EventLog` を呼ぶだけなので、変わりません。

</details>

**問2.** `httpapi` で `domain.NewBody` を呼び、長すぎる本文をユースケースの前に拒否したいと考えました。何が止めますか。なぜ止めるのですか。

<details>
<summary>答え</summary>

go-arch-lint が止めます。`httpapi` の `mayDependOn` は `inport` だけです。

ハンドラーがドメインの規則を呼べると、規則による判定がユースケースの外に散ります。ユースケースを読んでも、どの順で何を判定しているかが分からなくなります。

</details>

**問3.** `memdelivery` は、ボブの WebSocket の接続を持っていますか。

<details>
<summary>答え</summary>

持っていません。持っているのは `outport.MessageSink` の値です。中身は、ユースケースがハンドラーの口を包んだ `deliverySinkAdapter` です。接続を扱うのは `httpapi` だけで、`memdelivery` は通信の方式を知りません。

</details>

## 次に読む資料

`02-clean-architecture/03-domain.md`(準備中)

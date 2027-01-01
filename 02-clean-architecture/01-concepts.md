# Clean Architecture の考え方

## この資料で分かること

- 関心の分離で、何と何を分けるのか
- 依存規則が禁じることと、Go のコードでの見分け方
- 呼び出しの向きと依存の向きを逆にする仕組み(依存性逆転)
- 書籍の考え方と、ca-chat-app が加えた規則(飛ばし禁止)の違い

先に読む資料: [ca-chat-app とは](../01-overview/01-what-is-ca-chat-app.md)、[システムの全体像](../01-overview/02-system-overview.md)

## 関心の分離

関心の分離は、**変わる理由が違うものを、別の場所に置く**という考え方です。Clean Architecture に限らない、設計の一般的な原則です。

チャットのメッセージを1通送る処理には、次の関心が含まれています。

| 関心 | 変わるきっかけ | ca-chat-app での置き場所 |
|---|---|---|
| 本文は2,000文字まで。空の本文は送れない | サービスの規則を変える | `domain` |
| ログインを確かめ、本文を検証し、保管してから、会話の参加者に届ける | 操作の手順を変える | `usecase` |
| HTTP の要求から値を取り出し、結果を JSON で返す | 通信の形を変える | `httpapi` |
| PostgreSQL に書き込む | 保管先や表の形を変える | `pgstore` |
| 接続中の端末を覚えておき、そこへ届ける | サーバーの台数を増やす | `memdelivery` |

分けずに書くと、次のようになります。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
func sendMessage(w http.ResponseWriter, r *http.Request) {
	var in struct{ Body string }
	json.NewDecoder(r.Body).Decode(&in)
	if in.Body == "" || utf8.RuneCountInString(in.Body) > 2000 {
		http.Error(w, "invalid body", http.StatusUnprocessableEntity)
		return
	}
	db.Exec("INSERT INTO messages (body) VALUES ($1)", in.Body)
	for _, conn := range connections {
		conn.Write(r.Context(), websocket.MessageText, []byte(in.Body))
	}
}
```

短くて読みやすいのですが、困ることが3つあります。

- 「2,000文字まで」を確かめるテストに、HTTP の要求とデータベースが要ります。
- 同じ規則を、HTTP ではない入口から使えません。
- 保管先を替える人が、本文の規則と同じ関数を書き換えます。

ca-chat-app では、本文の規則は次の場所にあります。コメントの `MSG-01` などは、[仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の項目のIDです。MSG-01 は文字の並びの正しさ、MSG-02 は長さの上限を定めています。

[domain/body.go の NewBody の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L27-L35)

```go
func NewBody(raw string) (Body, error) {
	// MSG-01: Unicode のスカラー値の列として、正しくない。
	if !utf8.ValidString(raw) {
		return Body{}, ErrBodyInvalidChar
	}
	// MSG-02: 長さが、上限を超える。
	if utf8.RuneCountInString(raw) > MaxBodyLength {
		return Body{}, ErrBodyTooLong
	}
```

HTTP もデータベースも出てきません。文字列を渡すだけで、規則を確かめられます。

## 依存規則

分けた部品は、互いを使わなければ動きません。そこで問題になるのが、**どちらがどちらを知ってよいか**です。

Clean Architecture は、ソフトウェアを同心円に分けます。内側ほど方針(サービスの規則や操作の手順)に近く、外側ほど手段(Web やデータベース)に近づきます。著者 Robert C. Martin の記事は、依存規則を次のように述べています。

> source code dependencies can only point inwards
>
> — [The Clean Architecture](https://blog.cleancoder.com/uncle-bob/2012/08/13/the-clean-architecture.html)(2012年。2027-01-01 に確認)

ソースコードの依存は、内側にだけ向けてよい、という規則です。記事は続けて、外側で宣言されたものの名前を内側のコードに書いてはならない、と説明しています。関数、型、変数のどれも同じです。外側で使うデータの形も、内側に持ち込みません。

```mermaid
flowchart LR
  A["外側<br>Web<br>データベース"] --> B["アダプター<br>外側の形と<br>内側の形をつなぐ"] --> C["ユースケース<br>操作の手順"] --> D["ドメイン<br>規則"]
```

矢印は「左が右を知っている」ことを表します。逆向きの矢印は引けません。

### 依存は、import で見分けられる

ここでいう依存は、**ソースコードの中で相手の名前を書くこと**です。実行時に呼ぶかどうかではありません。

Go では、別のパッケージの名前を書くために、そのパッケージを `import` する必要があります。そのため、ファイルの先頭を見れば依存が分かります。メッセージの送信の手順を書いたファイルの `import` は、これだけです。

[usecase/send_message.go の import](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L3-L11)

```go
import (
	"context"
	"errors"
	"time"

	"github.com/AkinoriS83/ca-chat-app/server/internal/domain"
	"github.com/AkinoriS83/ca-chat-app/server/internal/inport"
	"github.com/AkinoriS83/ca-chat-app/server/internal/outport"
)
```

`net/http` も `database/sql` もありません。送信の手順は、HTTP で呼ばれることも、PostgreSQL に書かれることも知りません。

Go は、パッケージが直接または間接に自分自身を `import` することも禁じています([Go の言語仕様「Import declarations」](https://go.dev/ref/spec#Import_declarations)。2027-01-01 に確認)。2つのパッケージが互いに知り合う形は、コンパイルの時点で失敗します。ただし、コンパイラーは循環を止めるだけで、どちらが内側かは知りません。向きの検査には別の道具が要ります(`02-clean-architecture/11-enforcing-structure.md`)。

## 依存性逆転

依存規則を守ろうとすると、すぐに困る場面があります。ユースケースはメッセージを保管しなければなりません。しかし、保管のコード(`pgstore`)は外側にあります。素直に書くと、ユースケースが `pgstore` を `import` することになり、依存が外側を向きます。

解決の手順は3つです。

**1. 内側が、してほしいことをインターフェイスとして定義する。** ca-chat-app では、これを出力ポートと呼び、`outport` パッケージに置きます。

[outport/outport.go の MessageStore と Save](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L15-L32)

```go
// MessageStore は、会話と、メッセージを保管する。
type MessageStore interface {
	// …(略)
	Save(ctx context.Context, pair domain.Pair, draft domain.Draft) (msg domain.Message, created bool, err error)
```

**2. ユースケースは、そのインターフェイスだけを使う。** `u.store` の型は `outport.MessageStore` です。相手が PostgreSQL かどうかは、ここからは分かりません。

[usecase/send_message.go の保管](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L83-L86)

```go
	msg, created, err := u.store.Save(ctx, pair, domain.Draft{Sender: op.actor, SendID: sendID, Body: body, SentAt: sentAt})
	if err != nil {
		return inport.MessageOutput{}, op.fail("メッセージを保管できなかった", err)
	}
```

**3. 外側が、そのインターフェイスを実装する。** `pgstore` が `outport` を `import` します。

[pgstore/pgstore.go の Store](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L123-L128)

```go
// Store は、outport.MessageStore、outport.Accounts、outport.Sessions を実装する。
type Store struct {
	db *sqldb.DB
}

var _ outport.MessageStore = (*Store)(nil)
```

結果はこうなります。実線が `import`、点線が実行時の呼び出しです。

```mermaid
flowchart LR
  U["usecase<br>SendMessage"] -->|import| O["outport<br>MessageStore"]
  P["pgstore<br>Store"] -->|import| O
  U -.->|実行時に Save を呼ぶ| P
```

実行時には、ユースケースが `pgstore` を呼びます。しかし `import` の矢印は、どちらも内側の `outport` を向いています。呼び出しの向きと逆を向いた依存が生まれるので、依存性逆転(Dependency Inversion)と呼びます。

### Go では「実装する」と書かない

Go のインターフェイスは、必要なメソッドを持つ型なら自動的に満たされます。Java や C# の `implements` に当たる宣言はありません([Go の言語仕様「Implementing an interface」](https://go.dev/ref/spec#Implementing_an_interface)。2027-01-01 に確認)。

上の引用の最後の行は、その確認です。`*Store` の値を `outport.MessageStore` の変数に入れようとしているので、メソッドが足りなければコンパイルが失敗します。変数の名前が `_` なので、値は使われません。

### 誰が両者をつなぐのか

ユースケースは `pgstore` を知りません。そこで、両方を知っている場所が1つ要ります。ca-chat-app では、プログラムの起動点と `app` パッケージがその役割を持ち、合わせて「組み立て」と呼びます。

[cmd/server/main.go で保管先を渡す箇所](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L66-L75)

```go
	handler, closeStreams, runPurge, waitDetached := app.New(app.Config{
		Accounts:    store,
		Sessions:    store,
		Messages:    store,
		// …(略)
		Log:         logw,
	})
```

`store` は `pgstore` が作った値です。ユースケースは、これを `outport.MessageStore` として受け取ります。

### 逆転で得られるもの

- **テスト**: ユースケースのテストは、`MessageStore` を[テスト用の偽の実装](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/fakes_test.go)に替えます。データベースは要りません。
- **変更の範囲**: SQL や表の形を変えても、`Save` の約束が同じなら、ユースケースは変わりません。
- **差し替え**: 配信の宛先は、今はプロセスのメモリにあります。複数のサーバーで共有する仕組みに替えるときも、替えるのは出力ポートの実装です([ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md)「理由」)。

## ca-chat-app が加えた規則: 飛ばし禁止

依存規則を守っていても、書けてしまう近道があります。ハンドラー(HTTP の要求を受ける部品)が `outport.MessageStore` を受け取り、`History` を直接呼んで会話の履歴を返す、というものです。

ハンドラーは外側、`outport` は内側なので、依存の向きは正しいのです。しかし、履歴を読むユースケースが行っている2つの確認を通りません。

[usecase/read_history.go の最初の2つの確認](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/read_history.go#L37-L43)

```go
	if _, err := authenticate(ctx, u.sessions, op, in.Token); err != nil {
		return inport.ReadHistoryOutput{}, err
	}
	conv, err := findJoinedConversation(ctx, u.store, op, in.ConversationID)
	if err != nil {
		return inport.ReadHistoryOutput{}, err
	}
```

ログインしているか、その会話の参加者かを確かめる処理です。飛ばすと、他人の会話が読めてしまいます。

そこで ca-chat-app は、**アダプターがユースケースを通らずに、ほかのアダプターへ到達すること**を禁じています。これを「飛ばし禁止」と呼びます([仮説](../../../../ca-chat-app/blob/v0.1.0/docs/hypothesis.md)「仮説の本体」)。

```mermaid
flowchart LR
  H["ハンドラー"] --> U["ユースケース"] --> O["出力ポート<br>実装は<br>pgstore など"]
  H --x|飛ばし禁止| O
```

この図の矢印は呼び出しです。

### 2つの規則の違い

| | 依存規則 | 飛ばし禁止 |
|---|---|---|
| 出所 | Clean Architecture(一般論) | ca-chat-app が加えた規則 |
| 禁じること | 内側が外側を知ること | アダプターがユースケースを通らずに、ほかのアダプターへ到達すること |
| 違反の例 | ユースケースが `pgstore` を `import` する | ハンドラーが出力ポートを直接呼ぶ |
| 守るとできること | 外側を替えても、内側が変わらない | システムの振る舞いが、ユースケースを読めば分かる |

飛ばし禁止は、書籍の依存規則ではありません。仮説の文書自身が「書籍の依存規則そのものではなく、追加ルールとしての意図的な採用である」と書いています。上で引いた記事にも、層を飛ばすことを禁じる記述も許す記述もありません。書籍の本文は、この資料では確かめていません。

### なぜ加えたか

仮説は、理由を3つ挙げています。

1. 「ハンドラーがリポジトリ(保管の部品)を直接呼ぶ」ことは、AI が最も取りやすい近道である。ca-chat-app は AI と開発しているので、その防波堤にする。
2. `import` の制約として機械的に検査できるので、守らせる費用が安い。
3. 振る舞いを知る場所が1箇所になる。アダプターどうしが直接つながった処理は、ユースケースを読んでも見つからない。

### 代わりに払うもの

ほとんど何も判断しないユースケースも書くことになります。たとえば [CurrentUser](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/current_user.go)(ログインしている利用者を返す操作)は、ログイン状態を確かめた後は、利用者を引いて詰め替えるだけです。

ca-chat-app は、この費用を数えて振り返ることにしています(仮説「チェックポイント」)。得失は `02-clean-architecture/13-tradeoffs.md` で扱います。

## なぜこうしたか

「必要になるまで作らない」という YAGNI の原則からすると、最初から層とインターフェイスを置くのは早すぎる抽象化に見えます。ca-chat-app は、**構造に限って**先に作ることを選びました。理由は[仮説](../../../../ca-chat-app/blob/v0.1.0/docs/hypothesis.md)にあります。

構造の先行と、飛ばし禁止の範囲について、採らなかった案は次のとおりです。

| 採らなかった案 | 理由 |
|---|---|
| 必要になってから層を分ける。AI はリファクタリングも安くする | AI が得意なのは局所的なリファクタリングで、構造のないコード全体にまたがるものは苦手だから(仮説「想定される反論と応答」) |
| アダプターに、ドメインの型の参照も一律に禁じる | すべての境界で詰め替えが要り、境界の要素を必要な箇所に絞る方針と矛盾するから(仮説「仮説の本体」) |

2行目の「どのアダプターにドメインの型を見せるか」は、次の資料で扱います。

## つまずきやすい点

- **呼び出しの向きで依存を判断しない。** ユースケースが実行時に `pgstore` を呼ぶのは正常です。見るのは `import` です。
- **インターフェイスを置くだけでは逆転しない。** 大事なのは、内側の側で定義することです。`MessageStore` を `pgstore` の中で定義すると、ユースケースは結局 `pgstore` を `import` します。
- **「内側」は「下」ではない。** よくある3層の図では、データベースが一番下の土台です。Clean Architecture では、データベースは外側の手段の1つです。
- **依存規則を守っていても、飛ばせる。** ハンドラーから出力ポートへの `import` は内向きです。止めているのは飛ばし禁止です。

## 確認問題

**問1.** `usecase` のファイルに `pgstore` の `import` を書きました。依存規則と飛ばし禁止の、どちらに反しますか。

<details>
<summary>答え</summary>

依存規則です。内側のユースケースが、外側の `pgstore` の名前を知ることになります。必要な操作を `outport` のインターフェイスに加え、`pgstore` に実装させます。

</details>

**問2.** ハンドラーが `outport.Accounts` を受け取り、`FindByHandle` を直接呼んで、会話の相手を探すようにしました。どちらの規則に反しますか。何が抜けますか。

<details>
<summary>答え</summary>

飛ばし禁止です。`import` の向きは内向きなので、依存規則には反しません。

相手を探すユースケース [FindConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/find_conversation.go) が行っている、ログイン状態の確認、頻度の上限、自分自身を相手にできないことの判定が抜けます。

</details>

**問3.** `MessageStore` インターフェイスを、`outport` ではなく `pgstore` パッケージに置くと、何が起きますか。メソッドの形は同じとします。

<details>
<summary>答え</summary>

ユースケースが `MessageStore` という名前を書くために、`pgstore` を `import` することになります。依存が外側を向き、依存規則に反します。インターフェイスがあっても、定義する場所が外側なら逆転になりません。

</details>

## 次に読む資料

[層とパッケージ](02-layers-and-packages.md)

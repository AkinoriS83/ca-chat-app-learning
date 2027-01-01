# このコードを読むための Go

## この資料で分かること

- サーバーのコードに出てくる Go の書き方のうち、ほかの言語から来た人が引っかかりやすいもの
- エラー、`context`、goroutine とチャネルを、ca-chat-app がどう使っているか
- 見慣れない記号に出会ったとき、どこを見ればよいか

先に読む資料: [システムの全体像](../01-overview/02-system-overview.md)

Go の入門書ではありません。変数や `for` の書き方は省き、このコードを読むのに要るものだけを、実際のコードで説明します。文法を順に学びたい人には、公式の [A Tour of Go](https://go.dev/tour/) があります。

この資料で「言語仕様」と書いたものは、[The Go Programming Language Specification](https://go.dev/ref/spec) です。それぞれの節は 2027-01-02 に確かめました。

## パッケージと名前

### 1つのディレクトリが、1つのパッケージ

同じディレクトリの `.go` ファイルは、同じパッケージに属します。ファイルの間に `import` は要りません。`pgstore` の `secrets.go` に書いた `errNotReplaced` は、`contacts.go` からもそのまま使えます。

そのため、知らない名前に出会ったら、次の順で探します。

| 書き方 | 探す場所 |
|---|---|
| `restoreUser(…)` のように、前に何も付かない | 同じファイル、同じディレクトリのほかのファイル、Go の組み込み(`len`、`append`、`close` など) |
| `domain.NewBody(…)` のように、`パッケージ.名前` の形 | ファイルの先頭の `import` にあるパッケージ |
| `h.reject(…)` のように、`変数.名前` の形 | その変数の型のメソッドか、項目 |

### 大文字で始まる名前だけが、外から見える

`public` や `private` という語はありません。名前の最初の文字が大文字なら、ほかのパッケージから使えます。小文字なら使えません(言語仕様「Exported identifiers」)。構造体の項目とメソッドにも、同じ規則が当てはまります。

[domain/secret.go の Secret](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/secret.go#L26-L40)

```go
type Secret struct {
	value string
}

// NewSecret は、認証に用いる秘密の、長さを検証する。文字の種類は、問わない。
func NewSecret(raw string) (Secret, error) {
	length := utf8.RuneCountInString(raw)
	if length < minSecretLength {
		return Secret{}, ErrSecretTooShort
	}
	if length > maxSecretLength {
		return Secret{}, ErrSecretTooLong
	}
	return Secret{value: raw}, nil
}
```

`Secret` は外から使えますが、中の `value` は小文字なので、`domain` の外からは読むことも書くこともできません。中身の入った `Secret` を作る道は `NewSecret` だけになります。長さを確かめていないパスワードを、`Secret` として渡すことはできません([検証を通った値だけを型にする](../02-clean-architecture/03-domain.md#検証を通った値だけを型にする))。

`New…` という名前の関数は、ほかの言語のコンストラクターに当たります。言語の機能ではなく、慣習です。

## 型

### 構造体とメソッド

Go にクラスはありません。データは構造体で、操作は型に付けたメソッドで書きます。継承もありません。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
func (s *Store) Close() error { return s.db.Close() }
//    ^^^^^^^^ レシーバー。ほかの言語の this や self に当たる。名前は自分で付ける
```

`*Store` は「`Store` へのポインター」です。`Store` のように `*` のないレシーバーは、呼ばれるたびに値の写しを受け取ります。ca-chat-app では、状態を持つもの(`Store`、`Handler`、`Registry`)がポインター、変わらない値(`Secret`、`Pair`)が写しです。

### 基本の型に、名前を付ける

[domain/token.go の TokenHash](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/token.go#L26)

```go
type TokenHash [sha256.Size]byte
```

`TokenHash` は32バイトの配列ですが、ただの配列とは別の型です。`domain.UserID` も中身は文字列ですが、`string` の変数をそのまま渡すとコンパイルが失敗します。`string(user.ID)` や `domain.UserID(id)` のような書き方は、この2つの間の変換です。

pgstore で見かける `token[:]` は、配列をスライスにする書き方です。SQL の引数には、バイトのスライスとして渡します。

### ゼロ値

Go の変数は、宣言しただけで必ず決まった値を持ちます。数は `0`、文字列は `""`、ポインターやスライスやインターフェイスは `nil` です。構造体は、すべての項目がゼロ値になります(言語仕様「The zero value」)。

便利な反面、**値を入れ忘れても動いてしまいます**。ca-chat-app は、これを逆手に取っています。

[outport/outport.go の SecretReplaceResult](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L220-L229)

```go
type SecretReplaceResult int

const (
	// SecretReplaced は、置き換えた。
	SecretReplaced SecretReplaceResult = iota + 1
	// SecretTargetGone は、判定の前提にした対象(再設定の申し込み、操作した端末のログイン状態)が、ない。
	SecretTargetGone
	// SecretStale は、保管している秘密が、判定に使った値と、一致しない。
	SecretStale
)
```

`iota` は、定数の並びの中で 0、1、2 と増える値です(言語仕様「Iota」)。`iota + 1` とすると、最初の `SecretReplaced` が 1 になり、**0 はどの結果でもなくなります**。結果を入れ忘れた `0` を、「置き換えた」と取り違えることがありません。2つ目以降の定数は、型と式を省くと、上と同じものが繰り返されます。

組み立てで構造体の項目を省いても、コンパイルは通り、中身は `nil` になります。[組み立ての資料](../02-clean-architecture/09-composition-root.md)で扱った、`Config` の項目の書き忘れがこれです。

### 「ない」を、ポインターで表す

文字列のゼロ値は `""` です。`string` のままだと、「空文字を送ってきた」と「項目がなかった」を見分けられません。見分けたい場所では `*string` を使い、「なかった」を `nil` で表します。

[httpapi/request.go の loginJSON](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L41-L44)

```go
type loginJSON struct {
	Contact *string `json:"contact"`
	Secret  *string `json:"secret"`
}
```

`*in.Contact` と書くと、ポインターの指す値を取り出します。`nil` のまま取り出すと、実行時の異常(パニック)になります。取り出す前に `nil` でないことを確かめるか、`valueOrEmpty` のような関数を通します。

バッククォートで囲んだ部分は**タグ**といい、項目に付ける注釈です。Go 自身は意味を解釈しません。ここでは JSON のライブラリが、項目の名前として読みます。

### インターフェイス

インターフェイスは、必要なメソッドを持つ型なら自動的に満たします。「実装する」という宣言はありません。`var _ outport.MessageStore = (*Store)(nil)` という行は、その確認です。[考え方の資料](../02-clean-architecture/01-concepts.md#go-では実装すると書かない)で説明しました。

## 関数

### 戻り値が複数ある

Go の関数は、値をいくつでも返せます。ca-chat-app でよく見る形は3つです。

| 形 | 意味 | 例 |
|---|---|---|
| `(値, error)` | 失敗しうる操作 | `NewSecret` |
| `(値, bool)` | 読めたか、あったかを添える | `readBody` |
| `(値, bool, error)` | 「なかった」と「調べられなかった」を分ける | `FindSession` |

`:=` は、宣言と代入を同時に行います。使わない値は `_` で受けます。`_ = conn.CloseNow()` のように単独で使う行は、「エラーが返ることは知っているが、ここでは見ない」という意思表示です。

### defer

`defer` を付けた呼び出しは、囲んでいる関数から戻る時に実行されます。途中の `return` で戻っても、パニックでも実行されます。複数あれば、書いた順と逆に実行されます(言語仕様「Defer statements」)。

[memdelivery/memdelivery.go の Register](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery.go#L38-L49)

```go
func (r *Registry) Register(user domain.UserID, session domain.SessionID, sink outport.MessageSink) (unregister func()) {
	r.mu.Lock()
	defer r.mu.Unlock()
	id := r.next
	r.next++
	r.registrations[id] = registration{user: user, session: session, sink: sink}
	return func() {
		r.mu.Lock()
		defer r.mu.Unlock()
		delete(r.registrations, id)
	}
}
```

取ったロックを放す、開いた接続を閉じる、といった後始末を、取った行のすぐ下に書けます。

### 関数も値

上の `Register` は、関数を返しています。返した関数は、外側の変数(`r` と `id`)を覚えています。呼ぶ側は番号を知らなくても、受け取った関数を呼ぶだけで、自分の登録を解除できます。

関数は引数にも渡せます。`httpapi` の `h.api(h.login)` は、`login` というメソッドを値として渡しています。`h.login` と書いた時点で `h` が覚えられるので、後から呼んでも同じ `h` の `login` が動きます(言語仕様「Method values」)。

### 型を引数に取る関数

[httpapi/request.go の readJSON](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L142-L149)

```go
func readJSON[T any](w http.ResponseWriter, r *http.Request) (in T, ok bool) {
	data, ok := readBody(w, r)
	if !ok || json.Unmarshal(data, &in) != nil {
		var none T
		return none, false
	}
	return in, true
}
```

`[T any]` は型の引数です。`readJSON[loginJSON](w, r)` と呼ぶと、`T` が `loginJSON` になり、戻り値の型も決まります。`any` は「どんな型でもよい」という条件です。

戻り値に `(in T, ok bool)` と名前が付いています。名前を付けた戻り値は、最初からゼロ値で用意された変数として使えます。

サーバーの本体のコードで、自分で型の引数を書いた関数は、この1つだけです。ほかは、型ごとに書いた短い関数で足りています(解釈)。

## エラー

### 例外はない

Go には `try` と `catch` がありません。失敗は、戻り値の `error` で伝えます。`error` は、`Error() string` を持つインターフェイスです。`nil` なら失敗していません。

そのため、`if err != nil { … }` が何度も出てきます。読みにくければ、まずこの `if` を飛ばし、残った行だけを追ってください。それが、うまくいったときの流れです。

### 包んで、見分ける

[usecase/operation.go の fail](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/operation.go#L35-L41)

```go
func (o *operation) fail(what string, err error) error {
	failed := fmt.Errorf("usecase: %s: %w", what, err)
	event := o.event(outport.EventFailure)
	event.Err = failed
	o.log.Record(event)
	return failed
}
```

`fmt.Errorf` の `%w` は、元のエラーを中に残したまま、説明を足します。文面は `usecase: ログイン状態を引けなかった: pgstore: …` のように、外から内へつながります。

中のエラーを見分けるには、2つの関数を使います([errors](https://pkg.go.dev/errors)。2027-01-02 に確認)。

| 関数 | 調べること | 使っている例 |
|---|---|---|
| `errors.Is(err, 値)` | 包まれたエラーの中に、その**値**があるか | `errors.Is(err, errDuplicateSend)` |
| `errors.As(err, &変数)` | 包まれたエラーの中に、その**型**のものがあるか。あれば変数に入れる | `errors.As(err, &rejection)` |

`errDuplicateSend` のように、比べるために用意したエラーの値は、`var errXxx = errors.New(…)` の形でファイルの上のほうに並んでいます。

`inport.Rejection` は、構造体に `Error` メソッドを付けてエラーにしたものです。拒否の理由を項目に持てるので、ハンドラーは `errors.As` で取り出し、応答を決められます([拒否と失敗を分ける](../02-clean-architecture/04-ports.md#拒否と失敗を分ける))。

Go 1.26 からは、変数を用意せずに書ける `errors.AsType` もあります。公式の文書は、多くの場合にこちらを勧めています(同上)。ca-chat-app は `errors.As` を使っています。

### わざと包まない場所

包むと、元のエラーの文面が外へ伝わります。値を含むエラーは、記録に個人の情報を出す原因になります。ca-chat-app には、`%w` を使わずに自分のエラーを返す場所があります(`smtpnotice`、`sqldb.Open`)。書き忘れではありません([元のエラーをあえて捨てる](../02-clean-architecture/08-outbound-adapters-others.md#元のエラーをあえて捨てる))。

## context: 「もうやめてよい」を伝える

多くの関数が、最初の引数に `ctx context.Context` を取ります。`ctx` は、処理の打ち切りを伝えるためのものです。

ハンドラーが使う `r.Context()` は、相手の接続が切れるか、ハンドラーから戻ると終わります([net/http「Request.Context」](https://pkg.go.dev/net/http#Request.Context)。2027-01-02 に確認)。同じ `ctx` を SQL の実行まで渡していくので、誰も待っていない問い合わせを続けずに済みます。

`ctx` は、新しい `ctx` を作る形で条件を足します。

| 関数 | できること | 使っている場所 |
|---|---|---|
| `context.Background()` | 終わらない、出発点の `ctx` | 起動点、WebSocket の接続 |
| `context.WithCancel(ctx)` | 自分で終わらせられる | `serveStream` |
| `context.WithTimeout(ctx, 5*time.Second)` | 時間が来たら終わる | メールの送信、サーバーの停止 |
| `context.WithoutCancel(ctx)` | 元が終わっても、終わらない | [切り離した処理](../02-clean-architecture/05-usecase.md#応答の後も続ける処理) |
| `context.AfterFunc(ctx, f)` | 終わったら `f` を呼ぶ | [メールの送信](06-mail-and-logging.md#期限を守る) |

公式の文書は、`ctx` を構造体に入れず、引数で渡すように勧めています([context](https://pkg.go.dev/context)「Overview」。2027-01-02 に確認)。

## 並行に動かす

### goroutine

`go f()` と書くと、`f` が並行に動き始め、呼んだ側は終わりを待たずに次へ進みます(言語仕様「Go statements」)。並行に動くこの流れを goroutine と呼びます。

`go` を書いていない場所にも、goroutine はあります。`net/http` のサーバーは、接続ごとに goroutine を作ってハンドラーを呼びます([net/http「Server.Serve」](https://pkg.go.dev/net/http#Server.Serve)。2027-01-02 に確認)。**ハンドラー、ユースケース、アダプターは、いつも同時に呼ばれうる**と考えて読みます。

### 共有するものは、ロックで守る

複数の goroutine が同じ変数に触れ、少なくとも1つが書き込むときは、順序を付ける仕組みが要ります。なければデータ競合という誤りです([Data Race Detector](https://go.dev/doc/articles/race_detector)。2027-01-02 に確認)。

`memdelivery`、`memlimit`、`streamSink` は `sync.Mutex` を持ち、触る前に `Lock`、終わったら `Unlock` を呼びます。`Mutex` はゼロ値のまま使えるので、初期化のコードは出てきません。使い始めた後に写してはいけません([sync「Mutex」](https://pkg.go.dev/sync#Mutex)。2027-01-02 に確認)。

ユースケースの構造体に `Mutex` がないのは、作った後に書き換える項目がないためです。1回の操作の状態は、`Execute` の中の変数に置いています。

`make server-test` は `-race` を付けて動かし、テストの間に起きたデータ競合を見つけます。

### チャネル

チャネルは、goroutine の間で値を渡す通路です。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
ch := make(chan int, 2) // 2つまで溜められる
ch <- 1                 // 送る。いっぱいなら、空くまで待つ
v := <-ch               // 受け取る。空なら、来るまで待つ
close(ch)               // もう送らないことを知らせる
```

ca-chat-app では、チャネルを3つの目的で使います。

**1. 値を渡す。** 配信の待ち行列 `queue` です。64件まで溜められます。

**2. 終わりを知らせる。** 値を送らず、`close` だけを使います。閉じたチャネルからの受け取りは、すぐに戻ります(言語仕様「Receive operator」)。待っている goroutine がいくつあっても、1回の `close` で全員に伝わります。

[httpapi/handler.go の Close](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L107-L110)

```go
// Close は、配信の接続を、すべて閉じさせる。サーバーが停止する時に呼ぶ。何度呼んでもよい。
func (h *Handler) Close() {
	h.closeOnce.Do(func() { close(h.done) })
}
```

`h.done` は、すべての配信の接続が待っているチャネルです。閉じたチャネルをもう一度閉じるとパニックになるので(言語仕様「Close」)、`sync.Once` で1回に限っています。型が `chan struct{}` なのは、渡す値がないことを示しています。`struct{}` は、項目のない構造体です。

**3. 数を限る。** パスワードの計算では、溜められる数を「同時に計算してよい数」として使います。

[secrethash/secrethash.go の compute](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/secrethash/secrethash.go#L93-L101)

```go
func (h *Hasher) compute(ctx context.Context, secret string, v hashed, size uint32) ([]byte, error) {
	select {
	case h.slots <- struct{}{}:
		defer func() { <-h.slots }()
	case <-ctx.Done():
		return nil, fmt.Errorf("secrethash: 計算の空きを待つ間に、終わった: %w", ctx.Err())
	}
	return argon2.IDKey([]byte(secret), v.salt, v.time, v.memory, v.threads, size), nil
}
```

`h.slots` は4つまで溜められるチャネルです。計算の前に1つ入れ、終わったら1つ取り出します。4つ埋まっていれば、入れられるまで待ちます。

### select

`select` は、複数のチャネルの操作を並べ、**最初に進められるものを1つ選びます**。どれも進められなければ待ちます。同時に複数が進められるときは、無作為に1つが選ばれます。`default` を書くと、どれも進められないときにそこへ進み、待ちません(言語仕様「Select statements」)。

上の `compute` は「空きができる」と「`ctx` が終わる」を並べています。空きを待っている間に利用者が接続を切れば、計算せずに戻ります。

`select` を読むときは、`default` があるかどうかを最初に見てください。

| 形 | 意味 | 例 |
|---|---|---|
| `default` がない | どれかが起きるまで待つ | `serveStream`、`compute` |
| `default` がある | 今できなければ、あきらめる | `streamSink.Deliver` |

無作為に選ばれることにも注意が要ります。「終わりの合図」と「次の値」が両方そろっていると、終わりが後回しになることがあります。[writeDeliveries](../02-clean-architecture/10-follow-a-request.md#1114-ボブの画面へ) が `select` を二重に書いて、終わりをもう一度確かめているのは、このためです。

### 終わるのを待つ

起動点は、期限を過ぎたものを消す処理を別の goroutine で動かし、終わるのを待ってから保管先を閉じます。

[cmd/server/main.go の消す処理](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L77-L86)

```go
	purgeCtx, stopPurge := context.WithCancel(ctx)
	purged := make(chan struct{})
	go func() {
		defer close(purged)
		runPurge(purgeCtx)
	}()
	defer func() {
		stopPurge()
		<-purged
	}()
```

`close(purged)` を `defer` にしているので、`runPurge` がどう終わっても知らせが届きます。最後の `<-purged` は、受け取った値を使わず、閉じられるのを待つだけの行です。`func() { … }()` は、その場で作った関数をすぐに呼ぶ書き方です。

数が決まっていない goroutine を待つときは、`sync.WaitGroup` を使います([切り離した処理](../02-clean-architecture/05-usecase.md#応答の後も続ける処理))。

## ca-chat-app の書き方の癖

言語の決まりではなく、このプロジェクトで繰り返し出てくる形です(解釈)。

- **コメントが、項目のIDを引く。** `AUTH-40` などは[仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の項目です。
- **パッケージの説明は、`package` の行の上にある。** `import` してよいものと、してはいけないことが書いてあります。新しいパッケージを読むときは、ここから始めます。
- **SQL と定数は、ファイルの上に集まっている。** 関数の中で見つからない名前は、上へ戻ると見つかります。
- **`errors.New` の文面に、パッケージの名前が付く。** 記録に `pgstore: …` とあれば、どの層で起きたかが分かります。

## つまずきやすい点

- **`err` を2回宣言している。** `if err := f(); err != nil` の `err` は、その `if` の中だけのものです。外側の `err` は変わりません。
- **`nil` のスライスは、空のスライスとして使える。** `var msgs []domain.Message` に、そのまま `append` できます。`append` は新しいスライスを返すので、`msgs = append(msgs, …)` と受け直します。
- **`switch` は、次の `case` に進まない。** `break` は要りません。中身のない `case` は「何もしない」という意味です。
- **`time.Duration` は、整数。** `10 * time.Second` のように単位を掛けて書きます。
- **日時の書式が、`YYYY-MM-DD` ではない。** Go は `2006-01-02T15:04:05` という決まった日時の書き方で、書式を表します。`sentAtLayout` の 2006 年には、意味がありません([time「Layout」](https://pkg.go.dev/time#pkg-constants)。2027-01-02 に確認)。
- **`for range 3` は、3回繰り返す。** 整数を直接回せます(言語仕様「For statements with range clause」)。

## 次に読む資料

[HTTP の API](02-http-api.md)

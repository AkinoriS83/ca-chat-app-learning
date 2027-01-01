# HTTP の API

## この資料で分かること

- `net/http` だけで、経路の振り分けと共通の確認をどう書いているか
- JSON の読み取りが、どこまで厳しいか
- 拒否と失敗を、どの状態コードと符号で返すか
- 画面のファイルの配布と、`Cache-Control` の使い分け

先に読む資料: [このコードを読むための Go](01-go-language.md)、[入力側のアダプター](../02-clean-architecture/06-inbound-adapters.md)

ハンドラーが何を判定してよいか、値をなぜ詰め替えるかは、[入力側のアダプター](../02-clean-architecture/06-inbound-adapters.md)で説明しました。この資料では、HTTP の道具としての側を見ます。

## net/http の部品

Go の標準ライブラリには、HTTP のサーバーが入っています。中心にあるのは、メソッドが1つのインターフェイスです。

<!-- 引用ではない -->
```go
// net/http の定義(説明のための抜き出し)
type Handler interface {
	ServeHTTP(ResponseWriter, *Request)
}
```

要求(`*Request`)を読み、応答を `ResponseWriter` に書く。それだけです。戻ると、その要求の処理は終わりです([net/http「Handler」](https://pkg.go.dev/net/http#Handler)。2027-01-02 に確認)。

`http.HandlerFunc(f)` は、同じ引数を持つふつうの関数を `Handler` に変えます。

## 経路

どの要求を誰に渡すかは、`http.ServeMux` が決めます。

[httpapi/handler.go の経路の一部](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L79-L89)

```go
	mux.Handle("GET /api/conversations", h.api(h.findConversation))
	mux.Handle("POST /api/messages", h.api(h.sendMessage))
	mux.Handle("GET /api/conversations/{conversationId}/messages", h.api(h.readHistory))
	mux.Handle("GET /api/conversation-list", h.api(h.listConversations))
	mux.Handle("GET /api/conversation-list/{conversationId}", h.api(h.readListedConversation))
	// 配信の接続だけは、固定のヘッダーを要さない。ブラウザの WebSocket は、ヘッダーを加えられないためである。
	mux.Handle("GET /api/stream", h.sameOriginOnly(h.stream))
	// 上のほかの /api/ は、方式が違う要求を含めて、見つからないことを示す。
	mux.Handle("/api/", h.api(h.unknownPath))
	// 端末の配布物。仕様の「要求」に当たらず、送信元の情報の判定を、当てない(ADR-0003)。
	mux.Handle("/", staticFiles(cfg.StaticDir))
```

`"GET /api/conversations/{conversationId}/messages"` は、メソッドとパスの組です。`{conversationId}` は、パスの区切り1つ分に当たり、ハンドラーでは `r.PathValue("conversationId")` で取り出します。この書き方は Go 1.22 から使えます([Go 1.22 の変更点](https://go.dev/doc/go1.22#enhanced_routing_patterns)。2027-01-02 に確認)。

### 当たるものが複数あれば、狭いほうが勝つ

`GET /api/session` は、`GET /api/session`、`/api/`、`/` の3つに当たります。選ばれるのは、最も狭い1つ目です。**登録の順は関係ありません**。どちらが狭いとも言えない2つを登録すると、起動の時にパニックになります([net/http「ServeMux」](https://pkg.go.dev/net/http#ServeMux)。2027-01-02 に確認)。

`/` で終わるパスは、その下のすべてに当たります。`/api/` は、定めのない API をまとめて受ける網です。

| 要求 | 当たる経路 | 応答 |
|---|---|---|
| `GET /api/session` | `GET /api/session` | 200 か 401 |
| `HEAD /api/session` | `GET /api/session` | 同じ。`GET` の経路は `HEAD` も受ける |
| `PUT /api/session` | `/api/` | 404 `not_found` |
| `GET /api/none` | `/api/` | 404 `not_found` |
| `GET /api` | (`ServeMux` が作る) | 307。`/api/` へ転送 |
| `GET /` | `/` | 画面の入り口 |

応答は、`v0.1.0` の写しのハンドラーに要求を渡して確かめました(2027-01-02)。

3行目に注目してください。パスはあるのにメソッドが違うとき、HTTP には 405 という状態コードがあり、`ServeMux` にも返す仕組みがあります。ca-chat-app では、メソッドを書かない `/api/` が代わりに当たるので、404 になります。

### 前置きの確認を、重ねる

`h.api(h.login)` は、`login` を包んだ新しい `Handler` を返します。

[httpapi/origin.go の api](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/origin.go#L33-L42)

```go
// api は、sameOriginOnly の確認に加えて、固定のヘッダーがある要求だけを、next へ渡す。配信の接続を除く、/api/ の経路に当てる。
func (h *Handler) api(next http.HandlerFunc) http.Handler {
	return h.sameOriginOnly(func(w http.ResponseWriter, r *http.Request) {
		if _, present := r.Header[clientHeader]; !present {
			h.reject(w, inport.ReasonCrossOrigin)
			return
		}
		next(w, r)
	})
}
```

確かめて、だめなら断って終わる。よければ `next` を呼ぶ。この形の関数は、一般にミドルウェアと呼ばれます。入れ子にすると、外側から順に動きます。

```mermaid
flowchart LR
  R["要求"] --> N["noStore"] --> A["allowedHostOnly"] --> M["ServeMux"]
  M --> S["sameOriginOnly"] --> C["api<br>固定のヘッダー"] --> L["login など"]
  M --> S2["sameOriginOnly"] --> ST["stream"]
  M --> F["staticFiles"]
```

`ServeMux` より前の2つは、すべての要求に効きます。後ろの2つは、登録する行で選びます。どの経路に何を当てているかが、`New` の一覧を見れば分かります。

確認の中身は [別のサイトからの要求への防御](../04-security/03-cross-origin-defense.md)で扱います。

## 要求を読む

### 大きさに、上限を置く

[httpapi/request.go の readBody](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L134-L138)

```go
// readBody は、要求の本体を、上限の大きさまで読む。超える場合と、読めない場合は、ok が false になる。
func readBody(w http.ResponseWriter, r *http.Request) (data []byte, ok bool) {
	data, err := io.ReadAll(http.MaxBytesReader(w, r.Body, maxBodyBytes))
	return data, err == nil
}
```

`http.MaxBytesReader` は、上限を超えて読もうとするとエラーを返し、可能なら接続も閉じさせます([net/http「MaxBytesReader」](https://pkg.go.dev/net/http#MaxBytesReader)。2027-01-02 に確認)。上限がなければ、大きな本体を送り続けるだけで、サーバーのメモリを使い切れます。

上限は 32,768 バイトです。本文の上限は2,000文字ですが、1文字は JSON の中で最大12バイトになります。絵文字のような文字を `\ud83d\ude00` の形で書くと、そうなります。上限ちょうどの本文が必ず通る大きさとして、24,142 バイトを超える切りのよい値を選んでいます([maxBodyBytes のコメント](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L20-L23))。

もう1つ、起動点が `ReadHeaderTimeout` を10秒に設定しています([main.go](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L24-L25))。ヘッダーを少しずつ送って接続を占める相手を、切るためです。本体を読む時間と応答を書く時間には、上限を設けていません。

### JSON を、厳しく読む

読み取りには `encoding/json/v2` を使います。Go 1.27 で、実験の指定なしに使えるようになったパッケージです。以前からある `encoding/json` より、既定が厳しくなっています([Go 1.27 の変更点](https://go.dev/doc/go1.27)。2027-01-02 に確認)。

`v0.1.0` の `loginJSON` に、いろいろな本体を読ませた結果です(2027-01-02 に、動かして確かめた)。

| 本体 | 結果 | `contact` |
|---|---|---|
| `{"contact":"a"}` | 読める | `"a"` |
| `{}`、`{"contact":null}` | 読める | `nil` |
| `{"contact":"a","x":1}` | 読める。知らない項目は読み飛ばす | `"a"` |
| `{"Contact":"a"}` | 読める。名前の大文字と小文字を区別する | `nil` |
| `{"contact":1}` | エラー。型が違う | — |
| `{"contact":"a","contact":"b"}` | エラー。同じ名前が2つある | — |
| `{"contact":"\ud800"}` | エラー。文字の並びが壊れている | — |
| `{"contact":"a",}`、`{"contact":"a"} {}` | エラー。形が崩れている | — |

`encoding/json` は、4つ目を大文字と小文字を無視して当て、6つ目を受け入れ、7つ目を別の文字(U+FFFD)に置き換えます([json/v2](https://pkg.go.dev/encoding/json/v2)「Security Considerations」ほか。2027-01-02 に確認)。

厳しいほうがよい理由は、**送った側と受けた側の解釈がずれないこと**です。同じ名前が2つある JSON は、読む道具によって、先の値を採ることも、後の値を採ることもあります([RFC 8259「4. Objects」](https://www.rfc-editor.org/rfc/rfc8259#section-4)。2027-01-02 に確認)。文字の置き換えが起きると、利用者が送った本文と、保管した本文が違ってしまいます。

ca-chat-app が v2 を選んだ直接の理由は、7つ目です。MSG-01 は、正しくない文字の並びを拒否すると定めています([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「決定」)。

### 送信だけは、2回読む

本文に壊れた文字があるときは、ただの「読み取れない」ではなく「使えない文字がある」と答える決まりです。ところが、v2 のエラーは、形の崩れと文字の壊れを見分ける値を持っていません(ADR-0003「確かめたこと、確かめていないこと」)。

[httpapi/request.go の readSendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L172-L191)

```go
func readSendMessage(w http.ResponseWriter, r *http.Request) (sendMessageJSON, inport.Reason) {
	data, ok := readBody(w, r)
	if !ok {
		return sendMessageJSON{}, inport.ReasonUnreadable
	}
	var in sendMessageJSON
	strictErr := json.Unmarshal(data, &in)
	if strictErr == nil {
		return in, 0
	}
	var lax sendMessageJSON
	if err := json.Unmarshal(data, &lax, jsontext.AllowInvalidUTF8(true)); err != nil {
		return sendMessageJSON{}, inport.ReasonUnreadable
	}
	var syntactic *jsontext.SyntacticError
	if errors.As(strictErr, &syntactic) && syntactic.JSONPointer == bodyPointer {
		return sendMessageJSON{}, inport.ReasonBodyInvalidChar
	}
	return sendMessageJSON{}, inport.ReasonUnreadable
}
```

1. 厳しく読む。通れば終わり。
2. だめなら、壊れた文字を許す指定で読み直す。これもだめなら、形が崩れている。
3. 読み直しが通ったなら、悪いのは文字だけ。最初のエラーの場所が `/body` なら、本文の文字が壊れている。

2回目に読んだ値(`lax`)は使いません。**原因を調べるためだけの読み直し**です。

### 送信元を、ヘッダーから取らない

頻度の上限を数えるために、送ってきた相手のアドレスを使います。

[httpapi/request.go の source](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L108-L116)

```go
// source は、送信元を返す。要求を送ってきた接続の、相手のアドレスであり、ポートを含めない。
// 転送の経路を示すヘッダーは、読まない。要求が、送信元を偽れるためである。
func source(r *http.Request) string {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		return r.RemoteAddr
	}
	return host
}
```

中継のサーバーを置く構成では、`X-Forwarded-For` というヘッダーに元のアドレスを入れることがあります。しかし、ヘッダーは誰でも好きな値を書けます。中継のない今の構成で信じると、送信元を変え続けて上限をすり抜けられます。

## 応答を書く

### 形

成功すれば 200 と JSON を返します。示すものがなければ `{}` です。拒否と失敗は、次の形にそろえています。

```text
{"error": "body_too_long"}
```

`error` は、プログラムが見分けるための符号です。画面に出す文は、クライアントが符号から選びます。サーバーが文を返さないので、言語を切り替えても API は変わりません(解釈)。

例外は `profile_invalid` だけです。識別名、表示名、パスワードのうち、どれがなぜ正しくないかを `fields` に添えます。

### 状態コード

| 状態コード | 使う場面 | 符号の例 |
|---|---|---|
| 400 | 読み取れない。必要な項目がない | `unreadable`、`invalid_input` |
| 401 | ログインが要る。ログインに失敗した | `login_required`、`login_failed` |
| 403 | 別のサイトからの要求 | `forbidden` |
| 404 | 見つからない | `not_found` |
| 409 | 識別名が使われている | `handle_taken` |
| 422 | 読めたが、値が規則に合わない | `body_too_long`、`contact_invalid` |
| 429 | 回数の上限に達した | `rate_limited`、`login_blocked` |
| 500 | 処理に失敗した | `internal` |

400 と 422 の違いは、**形を読めたかどうか**がおおよその目安です。422 は「内容の種類も文法も正しいが、指示を処理できない」ことを表します([RFC 9110「15.5.21. 422 Unprocessable Content」](https://www.rfc-editor.org/rfc/rfc9110#section-15.5.21)。2027-01-02 に確認)。

参加していない会話を指定したときは、403 ではなく 404 です。403 だと、その会話があることを教えてしまいます。

クライアントは、成功かどうかだけを状態コードで見て、拒否の種類は符号で見分けます([transport.ts の request](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L128-L161))。401 が2種類あるように、状態コードだけでは足りないためです。

500 の応答には、原因を書きません。データベースのエラーの文面などから、内部の構造が分かってしまうためです(CMN-02)。原因は記録に残します。

### 書く順序

[httpapi/response.go の writeJSON と writeBody](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L265-L280)

```go
// writeJSON は、成功の応答を書く。
func (h *Handler) writeJSON(w http.ResponseWriter, r *http.Request, operation string, v any) {
	data, err := json.Marshal(v)
	if err != nil {
		h.fail(w, r, operation, err)
		return
	}
	writeBody(w, http.StatusOK, data)
}

func writeBody(w http.ResponseWriter, status int, data []byte) {
	w.Header().Set("Content-Type", "application/json; charset=utf-8")
	w.WriteHeader(status)
	// 書き込みの失敗は、端末が、接続を閉じた場合などである。応答を、書き直せないため、何もしない。
	_, _ = w.Write(data)
}
```

`ResponseWriter` には順序の決まりがあります。ヘッダーを決め、状態コードを書き、本体を書く。状態コードを書いた後に `Header()` を変えても、効きません([net/http「ResponseWriter」](https://pkg.go.dev/net/http#ResponseWriter)。2027-01-02 に確認)。

JSON を `w` に直接書き出さず、いったん `data` に作っているのも、この順序のためです。作る途中で失敗しても、まだ何も送っていないので、500 に切り替えられます。

一覧の応答では、`make([]messageJSON, 0, len(…))` と、空のスライスを作っています。v2 は `nil` のスライスも `[]` と書きますが(`json/v2`「Marshal」。2027-01-02 に確認)、以前の `encoding/json` は `null` と書きます。

## メソッドの選び方

| メソッド | 使う場面 | 例 |
|---|---|---|
| `GET` | 読むだけ | 履歴、一覧 |
| `POST` | 新しく作る。手続きを進める | 送信、登録の申し込み、ログイン |
| `PUT` | 置き換える | パスワードの変更 |
| `PATCH` | 一部だけ変える | プロフィールの編集 |
| `DELETE` | 取り除く | ログアウト |

ログインは「ログイン状態を作る」、ログアウトは「取り除く」と見て、どちらも `/api/session` です。

`GET` は、状態の変更を求めないメソッドとされています([RFC 9110「9.2.1. Safe Methods」](https://www.rfc-editor.org/rfc/rfc9110#section-9.2.1)。2027-01-02 に確認)。ca-chat-app の `GET` も、保管しているデータを変えません。ただし `FindConversation` は、頻度の上限のために回数を数えます。

`PUT` は、同じ要求を繰り返しても結果が同じになるメソッドです(同「9.2.2. Idempotent Methods」)。パスワードの変更を2回送ると、2回目は「現在のパスワードが違う」と断られますが、保管された値は1回目と同じです(解釈)。

`POST` には、そのような約束がありません。送信の応答が届かなかったとき、送り直すと2通になりかねません。ca-chat-app は、送信ごとの識別子で見分けます([トランザクションとロック](05-transactions-and-locking.md#送り直しを見分ける))。

## 画面のファイルを配る

HTML、JavaScript、CSS は、標準ライブラリの `http.FileServer` が配ります。ca-chat-app が足したのは2つです。

**一覧を見せない。** `http.FileServer` は、`index.html` のないディレクトリを開くと、ファイルの一覧を返します。[noListing](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/static.go#L46-L71) は、そのようなディレクトリを「ない」ことにします。

**保たせ方を変える。** 次の節で説明します。

なお、`/index.html` を直接開くと、`./` への転送(301)になります。`http.FileServer` の決まりです([net/http「FileServer」](https://pkg.go.dev/net/http#FileServer)。2027-01-02 に確認)。

## Cache-Control: 保たせるか、保たせないか

ブラウザは、受け取った応答を保存して、次に使い回すことがあります。指定がなければ、どれだけ使うかはブラウザの判断です。ca-chat-app では、画面を更新した後に開き直しても、古い画面が出たことがありました(ADR-0003「検討した代替案」)。

そこで、2つに分けています。

| 応答 | 指定 | 意味 |
|---|---|---|
| API の応答、`index.html` | `no-store` | 保存してはいけない |
| `/assets/` の下のファイル | `max-age=31536000` | 1年の間、確かめずに使ってよい |

意味は [RFC 9111](https://www.rfc-editor.org/rfc/rfc9111#section-5.2.2)「5.2.2. Response Directives」で確かめました(2027-01-02)。

`/assets/` のファイルは、ビルドが中身から名前を作ります。中身が変われば、名前も変わります。同じ名前なら同じ中身なので、確かめる必要がありません。`index.html` は名前が変わらず、中に新しいファイルの名前が書いてあります。**入り口だけを毎回取り直せば、残りは自然に新しくなります。**

### 既定を厳しくし、例外だけを緩める

[httpapi/handler.go の noStore](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L97-L102)

```go
func noStore(next http.Handler) http.Handler {
	return http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Cache-Control", "no-store")
		next.ServeHTTP(w, r)
	})
}
```

すべての応答の一番外側で `no-store` を付けます。新しい API を足しても、付け忘れることはありません。

緩めるのは、`/assets/` のファイルを渡せたときだけです。

[httpapi/static.go の assetWriter](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/static.go#L37-L44)

```go
func (a *assetWriter) WriteHeader(status int) {
	switch status {
	// 304 の指定は、ブラウザが保ったものの指定を、置き換える。
	case http.StatusOK, http.StatusPartialContent, http.StatusNotModified:
		a.Header().Set("Cache-Control", assetsCacheControl)
	}
	a.ResponseWriter.WriteHeader(status)
}
```

`http.ResponseWriter` を包み、`WriteHeader` だけを差し替えています。状態コードが決まる瞬間に割り込むので、「200 なら保たせる、404 なら保たせない」と分けられます。パスだけで決めると、見つからなかったという応答まで1年保たせてしまいます。

構造体の中に `http.ResponseWriter` と型だけを書くと(埋め込み)、残りのメソッドはそのまま引き継がれます。

画面のファイルを渡せなかった応答(404)には、`no-store` も付きません。標準ライブラリが、ファイルを渡せないときに `Cache-Control` を取り除くためです([Go 1.23 の変更点](https://go.dev/doc/go1.23)。2027-01-02 に確認)。利用者の情報を含まないので、ADR-0003 はこれを受け入れています。

## なぜこうしたか

出所は、どれも [ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「検討した代替案」です。

| 採らなかった案 | 理由 |
|---|---|
| gRPC のように、定義から通信のコードを作る | 生成の道具と、ブラウザのための変換が増える。API の数に対して大がかり |
| `encoding/json` で読み、U+FFFD を使えない文字として断る | 利用者が自分で入力した U+FFFD まで断ってしまう |
| `index.html` を、使う前に更新の日時で確かめさせる(`no-cache`) | 以前の版に戻すと、古い画面が出た |
| 本体を書く関数の中で `no-store` を付ける | その関数を通らない応答(転送など)に付かない |
| 個人の情報を含む応答にだけ `no-store` を付ける | 含むかどうかを、応答ごとに見分けることになる |

Web フレームワークを使わない理由は、[入力側のアダプター](../02-clean-architecture/06-inbound-adapters.md#なぜこうしたか)にあります。

## つまずきやすい点

- **`writeErrorCode` を呼んでも、関数は終わらない。** 応答を書いた後に `return` が要ります。忘れると、断った要求の続きが動きます。
- **`r.Header["Origin"]` と `r.Header.Get("Origin")` は違う。** 前者はすべての値のスライスで、ヘッダーがないことと空であることを見分けられます。後者は最初の1つだけです。添字で書くときは、`X-Chat-Client` のように、単語の先頭を大文字にした形に限ります。
- **`curl` で試すと、403 になる。** 固定のヘッダーが要ります。`curl -H 'X-Chat-Client: 1' http://localhost:8080/api/session` なら、401 `login_required` が返ります。
- **`http.Error` は使わない。** 文字だけの応答になり、`{"error": …}` の形から外れます。
- **画面のファイルの 404 は、JSON ではない。** `/assets/none.js` は標準ライブラリが応答するので、`404 page not found` という文字です。

API の一覧は、ca-chat-app のディレクトリで `make api-doc` を実行すると、コードから作れます([仕組み](../06-quality-and-tools/05-api-doc-generator.md))。

## 次に読む資料

[WebSocket による配信](03-websocket.md)

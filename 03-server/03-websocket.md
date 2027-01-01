# WebSocket による配信

## この資料で分かること

- HTTP の要求が WebSocket の接続に切り替わるまでに、何が行き来するか
- 1つの接続を、いくつの goroutine がどう分担しているか
- 接続が終わる6つの場合と、そのときの閉じ方
- この接続が、まだしていないこと

先に読む資料: [HTTP の API](02-http-api.md)、[要求を追って、全層を通して読む](../02-clean-architecture/10-follow-a-request.md)

メッセージが `memdelivery` から接続の口に届くまでは、[要求を追って、全層を通して読む](../02-clean-architecture/10-follow-a-request.md#1114-ボブの画面へ)で見ました。この資料では、その口から先を扱います。

## なぜ、HTTP だけでは足りないか

HTTP では、ブラウザが要求を送り、サーバーが応答します。サーバーの側から話しかけることはできません。ボブの画面に新しいメッセージを出すには、ボブのブラウザが「届いていますか」と聞き続けるか、別の方法が要ります。

WebSocket は、1本の接続を開いたままにし、どちらからでも送れるようにする通信の方式です([RFC 6455](https://www.rfc-editor.org/rfc/rfc6455)。この資料での参照は、2027-01-02 に確認)。

今の ca-chat-app は、サーバーからブラウザへの向きだけを使います。一方向で足りるなら、Server-Sent Events という、より簡単な方式もあります。それでも WebSocket を選んだのは開発者の判断です。オンラインの表示と音声通話を後で作ることが決まっていて、方式を途中で替えると作り直しが大きいためです([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「理由」)。

送信や履歴の取得は、HTTP のままです。1つの要求に1つの応答が対応する処理は、HTTP が得意だからです。

## 接続を始める: ハンドシェイク

WebSocket の接続は、HTTP の `GET` から始まります。

```mermaid
sequenceDiagram
  participant B as ブラウザ
  participant S as サーバー
  B->>S: GET /api/stream<br>Upgrade: websocket<br>Sec-WebSocket-Key: …
  Note over S: 送信元とログインを確かめ<br>宛先として登録する
  S-->>B: 101 Switching Protocols<br>Sec-WebSocket-Accept: …
  Note over B,S: ここから先は WebSocket
  S-->>B: メッセージ
  S-->>B: メッセージ
```

`v0.1.0` の写しに要求を送ると、次の応答が返りました(2027-01-02)。

```text
HTTP/1.1 101 Switching Protocols
Cache-Control: no-store
Connection: Upgrade
Date: Fri, 01 Jan 2027 15:43:55 GMT
Sec-Websocket-Accept: s3pPLMBiTxaQ9kYGzzhZRbK+xOo=
Upgrade: websocket
```

`Sec-WebSocket-Accept` は、`Sec-WebSocket-Key` から計算した値です。サーバーが WebSocket を分かったうえで応じたことを、ブラウザが確かめるためのもので、利用者の認証ではありません(RFC 6455「1.3. Opening Handshake」)。

ログインの確認には、ふつうの要求と同じ Cookie を使います。ハンドシェイクは HTTP の要求なので、ブラウザが Cookie を添えてくれます。

一方、ブラウザの WebSocket は、URL と、サブプロトコルの名前しか指定できません([WebSockets Standard](https://websockets.spec.whatwg.org/#the-websocket-interface)。2027-01-02 に確認)。固定のヘッダーを足せないので、この経路だけは `h.api` ではなく `h.sameOriginOnly` を当てています。

### ハンドラーの手順

[stream](../02-clean-architecture/06-inbound-adapters.md#配信の接続もハンドラー) は、次の順に進みます。

1. 別のサイトからの要求でないかを確かめる。
2. URL を読み取れるかを確かめる。
3. 口(`sink`)を作り、`Subscribe` を呼ぶ。ログインを確かめ、宛先として登録する。
4. `websocket.Accept` で、接続を切り替える。
5. 接続が終わるまで、`serveStream` の中にいる。

3と4の順は、逆にできません。切り替えてから登録すると、その間に保管されたメッセージを届けられないためです。登録が先なら、切り替えの間に届いたものは、`sink` の待ち行列に溜まります。

ただし、これだけでは、登録より前に保管されたメッセージが抜けます。そこはクライアントが、**接続が成り立った後に履歴を取得する**ことで埋めます(MSG-19)。登録、切り替え、取得の順に並ぶので、すき間ができません。同じメッセージが両方から届くことはあり、クライアントが1つにまとめます。

### 失敗の応答を、そろえる

`websocket.Accept` は、ハンドシェイクを断るとき、自分で応答を書きます。本体は英語の説明文です。ほかの API と違う形になり、ライブラリの言葉も外へ出てしまいます。

[httpapi/stream.go の handshakeWriter の WriteHeader](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L218-L231)

```go
func (h *handshakeWriter) WriteHeader(status int) {
	if h.status != 0 {
		return
	}
	h.status = status
	if status != http.StatusSwitchingProtocols {
		return
	}
	for name, values := range h.header {
		h.w.Header()[name] = values
	}
	h.w.WriteHeader(status)
	h.upgraded = true
}
```

そこで、本物の `ResponseWriter` の代わりに `handshakeWriter` を渡します。101(切り替え)だけを通し、ほかは状態コードを覚えて捨てます。何が起きたかは、後で [rejectHandshake](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L58-L74) が状態コードから判断し、ほかの API と同じ形で答えます。

| ライブラリが書こうとした応答 | 返すもの |
|---|---|
| 101 を書いた後に失敗 | 何も返せない。記録だけする |
| 403(`Origin` が違う) | 403 `forbidden` |
| ほかの 400 番台(`Upgrade` がないなど) | 400 `unreadable` |
| そのほか | 500 `internal` |

`http.ResponseWriter` がインターフェイスなので、こうした割り込みができます。

## 1つの接続を、3つの goroutine で扱う

[httpapi/stream.go の serveStream](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L81-L111)

```go
func (h *Handler) serveStream(r *http.Request, conn *websocket.Conn, sink *streamSink, expiresAt time.Time) {
	// このスライスでは、接続を、サーバーから端末への向きにだけ使う。端末からのメッセージは、読まない。
	// 接続が閉じると、ctx が終わる。要求の ctx は、接続を受け付けた後には、使わない。
	ctx, cancel := context.WithCancel(conn.CloseRead(context.Background()))
	defer cancel()
	expired := time.NewTimer(time.Until(expiresAt))
	defer expired.Stop()

	stop := make(chan struct{})
	written := make(chan struct{})
	go func() {
		defer close(written)
		writeDeliveries(ctx, conn, sink.queue, stop)
	}()

	// …(略)
	// 書き込みの途中であっても、やめさせる。
	cancel()
	_ = conn.CloseNow()
	<-written
}
```

`select` の中身は[前に見ました](../02-clean-architecture/10-follow-a-request.md#接続を閉じる)。ここでは、誰が何をしているかを見ます。

| goroutine | 仕事 | 始まる場所 |
|---|---|---|
| 見張る | 終わりの合図を待ち、接続を閉じる | ハンドラー自身。`serveStream` の `select` |
| 書く | 待ち行列から取り出して、接続へ書く | `go func() { … }()` |
| 読む | ブラウザからの制御の知らせに応じ、切断に気付く | `conn.CloseRead` の中 |

ここに、メッセージを送った人の要求を処理する goroutine が、待ち行列へ入れる側として加わります。

```mermaid
flowchart LR
  D["送信した人の<br>要求の処理"] -->|Deliver| Q["待ち行列<br>64件"]
  Q --> W["書く"] --> C["接続"]
  C --> R["読む<br>CloseRead"]
  R -->|"切れたら<br>ctx を終える"| W
  X["見張る<br>select"] -->|"stop、cancel"| W
  T["終わりの合図<br>期限、停止など"] --> X
```

### 送らない相手からも、読み続ける

ブラウザから受け取るデータはないのに、なぜ読むのでしょうか。

WebSocket では、データのほかに制御の知らせが行き来します。閉じる(close)、生きているか確かめる(ping)、その返事(pong)です。**読まなければ、相手が閉じようとしていることにも気付けません**。

`CloseRead` は、読むための goroutine を始め、接続が閉じると終わる `ctx` を返します。ping と close には、ライブラリが応じます。データが届いた場合は、決まりに反したとして接続を閉じます([coder/websocket v1.8.17「Conn.CloseRead」](https://pkg.go.dev/github.com/coder/websocket@v1.8.17#Conn.CloseRead)。2027-01-02 に確認)。

この `ctx` を、書く側に渡しています。切断に気付くと `ctx` が終わり、書く側も止まります。

元にしているのは、要求の `r.Context()` ではなく `context.Background()` です。切り替えた後の接続は HTTP サーバーの手を離れるので、要求の `ctx` に頼ると予期しない動きになることがある、とライブラリが注意しています(同「Accept」)。

### 書くのは、1か所だけ

メッセージを書くのは `writeDeliveries` だけです。待ち行列から1件ずつ取り出すので、**入った順に書かれます**。もし届ける側がそれぞれ直接 `conn.Write` を呼ぶと、遅い接続の書き込みが終わるまで、送信した人の応答が待たされます。

順序について、もう1つ注意があります。待ち行列に入る順は、保管された順と同じとは限りません。2人が同時に送ると、後に保管されたほうが先に `Deliver` を呼ぶことがあるためです。クライアントは、届いた順ではなく、メッセージの順序(`position`)で並べます(ADR-0003「帰結」)。

### 待ち行列があふれたら

待ち行列は64件までです。いっぱいのときに届いた内容は捨て、その接続を閉じます。

なぜ、捨てて続けないのでしょうか。1件だけ抜けた画面が、何事もなかったように表示され続けるからです。閉じれば、抜けた状態が続くことはありません。次にアプリを開いたときに、履歴から読み直せます(解釈)。

64という数は、計測で決めたものではありません。本文がすべて上限の長さでも約0.5メガバイトに収まる値として置いた、とコメントにあります([streamQueueSize](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L15-L19))。

## 接続を終える

### 閉じる符号

WebSocket には、閉じる理由を数で伝える仕組みがあります。

| 範囲 | 使い道 |
|---|---|
| 1000〜2999 | 規格とその拡張が決めるもの。1000 は正常な終了、1008 は方針への違反 |
| 3000〜3999 | ライブラリやアプリが、登録して使うもの |
| 4000〜4999 | 登録せずに、アプリの中だけで使えるもの |

出所は RFC 6455「7.4. Status Codes」です。ca-chat-app は、自由に使える範囲から 4001 を「ログイン状態が終わった」に割り当てました。

1006 は特別です。相手から閉じる知らせが来ないまま切れたことを示すために、受け取る側だけが使います。送ってはいけない決まりです(同「7.4.1」)。クライアントが 1006 を見たら、「サーバーが何かを伝えた」のではなく「何も伝わらずに切れた」と読みます。

### 終わり方は6つ

| 起きたこと | `select` の枝 | 4001 を付けるか | クライアントの動き |
|---|---|---|---|
| ログアウト、パスワードの変更など | `sink.terminated` | 付ける | ログインの画面に替わる |
| ログインの期限が来た | `expired.C` | 付ける | 同上 |
| 待ち行列があふれた | `sink.overflow` | 付けない | 替わらない |
| サーバーが停止する | `h.done` | 付けない | 替わらない |
| ブラウザが閉じた、通信が切れた | `written` | — | — |
| 書き込みに失敗した | `written` | — | 替わらない |

4001 のときだけ、画面を替えます。「接続が切れた」と「ログインが終わった」は別のことだからです。電波が途切れただけで、ログインの画面に戻されては困ります。

なぜ、切れた後にログイン状態を問い合わせて確かめないのでしょうか。同じブラウザで別の利用者がログインし直した場合に、区別が付かないためです。Cookie はもう新しい利用者のものなので、問い合わせると「有効」と返ってきます([ADR-0011](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0011-delivery-stop-on-login-invalidation.md)「検討した代替案」)。

### 符号を、確実に届ける

[httpapi/stream.go の endSession](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L113-L120)

```go
// endSession は、待ち行列の残りを書き込ませずに、符号を付けて、接続を閉じる。
//
// 書き込みの途中の1件は、終わるのを待つ。途中でやめさせると、符号を送る前に、接続が切れるためである。
// 書き込みが進まない場合と、端末が応じない場合は、ライブラリが、それぞれ5秒でやめて、接続を切る。
func endSession(conn *websocket.Conn, stop chan<- struct{}) {
	close(stop)
	_ = conn.Close(statusSessionEnded, "")
}
```

ふつうに考えると、先に `cancel()` で書き込みを止めてから、閉じる符号を送りたくなります。しかし、それでは符号が届きません。

このライブラリは、書き込みの途中で `ctx` が終わると、**接続そのものを閉じます**([coder/websocket「Conn」](https://pkg.go.dev/github.com/coder/websocket@v1.8.17#Conn)。2027-01-02 に確認)。1件を途中まで書いた接続には、続きのデータとして読まれてしまうので、別の知らせを割り込ませられないためです(解釈)。

そこで、止め方を2段階にしています。

| 手段 | 効き方 |
|---|---|
| `close(stop)` | 次の1件を書き始めない。書きかけの1件は最後まで書く |
| `cancel()` | 書きかけでもやめる。接続も切れる |

`endSession` は `stop` だけを使い、`conn.Close` で符号を送ります。相手が応じない場合に備えて、ライブラリは送るのに5秒、返事を待つのに5秒の上限を持っています([Conn.Close](https://pkg.go.dev/github.com/coder/websocket@v1.8.17#Conn.Close)。2027-01-02 に確認)。その後で `serveStream` が `cancel()` と `CloseNow()` を呼び、残りを片付けます。

この順序は、[TestStreamCloseCodeWhileWriting](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream_test.go#L422) が、書き込みの途中で終わらせて確かめています。

### 最後に待つ

`serveStream` の最後の `<-written` は、書く goroutine が終わるのを待っています。待たずに戻ると、片付けが済んだ後の接続を、まだ誰かが使っているかもしれません。**自分が始めた goroutine は、戻る前に終わりを見届ける**、という形です(解釈)。

## クライアントの側

[api/transport.ts の openStream の前半](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L188-L199)

```ts
    openStream(onDelivery: (delivery: Delivery) => void, onSessionEnded: () => void): Stream {
      const url = new URL('/api/stream', origin);
      url.protocol = url.protocol === 'https:' ? 'wss:' : 'ws:';
      const socket = new WebSocket(url);
      const opened = new Promise<Result<null>>((resolve) => {
        socket.addEventListener('open', () => resolve({ kind: 'ok', value: null }));
        // 成り立つ前に、閉じた。ブラウザは、接続の拒否と、失敗を、見分けさせない。
        // 成り立った後に閉じた場合は、結果が、既に決まっており、何も起きない。
        socket.addEventListener('close', () => resolve({ kind: 'unreachable' }));
      });
      socket.addEventListener('close', (event: CloseEvent) => {
        if (event.code === SESSION_ENDED) onSessionEnded();
```

接続が成り立ったかどうかは `Promise` で、その後の出来事は呼び戻しの関数(コールバック)で伝えます。コメントにあるとおり、ブラウザは接続が断られた理由を教えてくれません。401 でも 500 でも、プログラムからは同じ「つながらなかった」に見えます。

`openStream` を使う側は、[状態と、即時の反映](../05-client/03-state-and-realtime.md)で扱います。

## まだ、していないこと

`v0.1.0` の配信には、次の仕組みがありません。[仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)は、後のスライスで扱うとしています(UC-13)。

- **つなぎ直し。** 接続が切れると、アプリを開き直すまで、新しいメッセージは届きません。
- **切断したことの表示。** 画面には、切れたことが出ません。
- **応答しない相手を見つけること。** サーバーから ping は送っていません。ノート PC を閉じたときのように、知らせなしに相手がいなくなると、気付くのは、書き込みか、TCP の生存確認が失敗したときです。Go の HTTP サーバーは、TCP の生存確認を既定で使います([net/http「Server.ListenAndServe」](https://pkg.go.dev/net/http#Server.ListenAndServe)。2027-01-02 に確認)。

足りないのは見落としではなく、必要なスライスまで作らないという決まりによるものです。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| ブラウザが、一定の間隔で問い合わせる | 即時に届かない | ADR-0003「検討した代替案」 |
| 送信なども、すべて WebSocket で行う | 要求と応答の対応、時間切れを自分で決めることになる | 同上 |
| `gorilla/websocket` を使う | 採らない決め手はない。前のプロジェクトで動いた実装を、そのまま移せるほうを選んだ | 同上 |
| ログインの終わりを、閉じる符号ではなく、メッセージの1つとして送る | 届けるものの種類が増え、口の形を決め直すことになる | ADR-0011「検討した代替案」 |
| クライアントが、一定の間隔でログイン状態を確かめる | すぐに替わらない。その間もサーバーは届け続ける | 同上 |

## つまずきやすい点

- **ブラウザの開発者ツールでは、1つの要求に見える。** 「ネットワーク」に状態 101 の `stream` が1行あり、届いたメッセージはその中の「メッセージ」に並びます。
- **`Close` と `CloseNow` は違う。** `Close` は符号を送り、相手の返事を待ちます。`CloseNow` は、あいさつなしに切ります。`defer` で呼んでいるのは `CloseNow` で、すでに閉じた接続に呼んでも困りません。
- **`streamSink` の `ended` は、接続が閉じたことではない。** 「もう受け取らない」という印です。接続を閉じるのは `serveStream` です。
- **サーバーの `Shutdown` は、この接続を待たない。** `closeStreams` を別に呼ぶ理由です([停止の順](../02-clean-architecture/09-composition-root.md#停止の順))。

## 次に読む資料

[PostgreSQL と pgx](04-postgresql-and-pgx.md)

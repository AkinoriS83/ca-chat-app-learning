# 入力側のアダプター

## この資料で分かること

- 入力側のアダプターの仕事と、ハンドラーに共通する形
- ハンドラーが自分で判定してよいことと、その理由
- ドメインの型を見せないために、値をどう詰め替えているか
- WebSocket の接続と、時間で動く部品が、同じ層に収まる理由

先に読む資料: [ユースケース](05-usecase.md)

## 外からのきっかけを、入力ポートの呼び出しに変える

入力側のアダプターは、外で起きたことをきっかけに入力ポートを呼ぶ部品です。ca-chat-app には2つあります。

| パッケージ | きっかけ | 呼ぶ入力ポート |
|---|---|---|
| [httpapi](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/httpapi) | HTTP の要求が届いた | 17 |
| [schedule](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/schedule) | 起動した、一定の時間が過ぎた | 1(`PurgeExpired`) |

どちらも `import` してよい層は `inport` だけです。ユースケースの型も、ドメインの型も、データベースも知りません。

`httpapi` の側から見ると、相手は入力ポートの集まりです。

[httpapi/handler.go の Config](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L21-L46)

```go
// Config は、ハンドラーが使うもの。すべて、指定する。
type Config struct {
	ApplyRegistration      inport.ApplyRegistration
	// …(略)
	Subscribe              inport.Subscribe
	// StaticDir は、端末の配布物の置き場所。
	StaticDir string
	// AllowedHost は、受け付ける名前(CMN-03)。ポートを、含めない。
	AllowedHost string
	// Log は、記録の書き込み先。
	Log io.Writer
}
```

項目の型は、どれも `inport` のインターフェイスです。中身がユースケースであることは、ここからは分かりません。テストでは偽の実装を入れます。

## ハンドラーの形

ハンドラーは、次の4つを順に行います。

1. 要求を読み取る。
2. 読み取った値を、入力ポートのデータ構造に詰める。
3. 入力ポートを呼ぶ。
4. 結果かエラーを、HTTP の応答に変える。

プロフィールの編集を見ます。

[httpapi/profile.go の editProfile](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/profile.go#L11-L25)

```go
// editProfile は、プロフィールの編集の要求を受ける(AUTH-43)。
func (h *Handler) editProfile(w http.ResponseWriter, r *http.Request) {
	const operation = "プロフィールの編集"
	in, ok := readJSON[editProfileJSON](w, r)
	if !ok {
		h.reject(w, inport.ReasonUnreadable)
		return
	}
	out, err := h.cfg.EditProfile.Execute(r.Context(), inport.EditProfileInput{Caller: caller(r), Handle: in.Handle, DisplayName: in.DisplayName})
	if err != nil {
		h.writePortError(w, r, operation, err)
		return
	}
	h.writeJSON(w, r, operation, toProfileJSON(out))
}
```

`if` は2つありますが、どちらも「読めたか」「エラーが返ったか」を見ているだけです。「識別名は3〜20文字」も「ログインしているか」も出てきません。AUTH-43 は、プロフィールの編集を定めた仕様の項目です。

17の操作のうち、ほとんどがこの形です。外れるものは3つあり、後で取り上げます。

| 操作 | 違うところ |
|---|---|
| `Login`、`Logout` | 成功すると Cookie を設定するか、消す |
| `Subscribe` | 1回の応答で終わらず、接続を保つ |

### 経路と、入力ポートの対応

どの要求でどのハンドラーを呼ぶかは、`New` の1か所に並んでいます。

[httpapi/handler.go の経路](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L67-L90)

```go
	mux := http.NewServeMux()
	mux.Handle("POST /api/registrations", h.api(h.applyRegistration))
	mux.Handle("POST /api/users", h.api(h.completeRegistration))
	mux.Handle("POST /api/session", h.api(h.login))
	mux.Handle("DELETE /api/session", h.api(h.logout))
	mux.Handle("GET /api/session", h.api(h.currentUser))
	// …(略)
	// 配信の接続だけは、固定のヘッダーを要さない。ブラウザの WebSocket は、ヘッダーを加えられないためである。
	mux.Handle("GET /api/stream", h.sameOriginOnly(h.stream))
	// 上のほかの /api/ は、方式が違う要求を含めて、見つからないことを示す。
	mux.Handle("/api/", h.api(h.unknownPath))
	// 端末の配布物。仕様の「要求」に当たらず、送信元の情報の判定を、当てない(ADR-0003)。
	mux.Handle("/", staticFiles(cfg.StaticDir))
	h.root = noStore(h.allowedHostOnly(mux))
```

URL、メソッド、入力ポートがほぼ1対1で並びます。経路の一覧は[アーキテクチャ概要](../../../../ca-chat-app/blob/v0.1.0/docs/architecture.md)「経路」にもあります。

`h.api` と `h.sameOriginOnly` は、ハンドラーを包んで前置きの確認を加える関数です。書き方の詳細は [HTTP の API](../03-server/02-http-api.md) で扱います。

## ハンドラーが判定してよいこと

要求がユースケースに届くまでに、次の確認があります。

```mermaid
flowchart TD
  R["要求"] --> H["1. 宛てた名前は<br>受け付ける名前か"]
  H --> O["2. 送信元の情報が<br>別のサイトを<br>示していないか"]
  O --> C["3. 固定の<br>ヘッダーがあるか"]
  C --> D["4. 読み取れるか"]
  D --> U["ユースケース<br>ログインの確認と<br>操作ごとの判定"]
```

1から4がハンドラーの判定です。まとめると2種類しかありません([ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「決定」)。

| 判定 | 項目 | 応答の符号 |
|---|---|---|
| 別の出所(ほかのサイトの画面)からの要求か(1〜3) | CMN-03 | `forbidden` |
| 要求を読み取れるか(4) | CMN-10、MSG-01 | `unreadable`、`body_invalid_char` |

3は、WebSocket の接続には当てません。ブラウザの WebSocket が、ヘッダーを加えられないためです。1から3の中身は [別のサイトからの要求への防御](../04-security/03-cross-origin-defense.md)で扱います。

この2つの拒否だけは、ユースケースを通りません。作るのは専用の関数です。

[httpapi/response.go の reject](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L186-L190)

```go
// reject は、ハンドラーが、口を呼ばずに作る拒否に、応答する。
// 作ってよい理由は、別の出所からの要求(CMN-03)と、読み取れない要求(CMN-10、MSG-01)に限る。
func (h *Handler) reject(w http.ResponseWriter, reason inport.Reason) {
	writeRejection(w, inport.Rejection{Reason: reason})
}
```

拒否の理由の型(`inport.Reason`)は入力ポートにあるので、ハンドラーは、書こうと思えばどの理由でも作れます。2種類に限ることは `import` の検査では守れず、レビューで確かめます(ADR-0001「帰結」)。

### 「読み取れない」とは何か

読み取れない要求とは、中身を取り出せない要求です。JSON の形が崩れている、大きさが上限を超える、文字の並びが壊れている、などが当たります。

項目が足りないだけの要求は、読み取れた要求です。ハンドラーは、足りない項目を `nil` のまま渡します。断るのはユースケースです。

| 送信の要求の本体 | ハンドラー | その後 |
|---|---|---|
| `{"body": "こん` | 拒否する(CMN-10) | 呼ばない |
| `{"body": 123}` | 拒否する(CMN-10) | 呼ばない |
| `{"body": "こんにちは"}` | 渡す | ユースケースが、宛先と識別子がないので拒否する(MSG-10) |
| `{"body": ""}` など空の本文 | 渡す | ユースケースが、空なので拒否する(MSG-04) |

境目をここに置いた理由は、**判定の順をユースケースに保たせるため**です([ADR-0003](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0003-client-server-communication.md)「理由」)。ハンドラーが項目の不足を先に断ると、ログインしていない人にも「項目が足りない」と答えることになります。仕様の順とも合わなくなります。

読み取れなかった要求をユースケースに渡す案もありました。しかし、渡す中身がありません。「読めなかった」ことを表すためだけの項目が入力のデータ構造に増えるので、採りませんでした(ADR-0003「検討した代替案」)。

### 表示言語だけは、読み方が違う

メールを送る操作は、要求に表示言語を添えます。この項目だけは、文字列でなくても要求を拒否しません。

[httpapi/request.go の textOrNil](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/request.go#L151-L162)

```go
// textOrNil は、値の種類を問わない形で読んだ項目が、文字列であれば、その値を返す。
// そのほか(項目がない、null、数、真偽の値、配列、オブジェクト)であれば、nil を返す。値の中身は、判定しない。
func textOrNil(value jsontext.Value) *string {
	if value.Kind() != '"' {
		return nil
	}
	var text string
	if json.Unmarshal(value, &text) != nil {
		return nil
	}
	return &text
}
```

LNG-07 は、知らない言語を添えた要求も断らずに英語で送ると定めています。`{"language": 1}` も、そこに含まれます。ほかの項目と同じ読み方をすると、数が来た時点で JSON の読み取りが失敗し、要求全体を断ってしまいます。そこで、値の種類を問わない `jsontext.Value` でいったん受け、文字列でなければ「値がない」ものとして渡します。

これは言語の判定ではありません。`"fr"` が来ても、ハンドラーはそのまま渡します。英語にすると決めるのは、[ドメインの規則](03-domain.md#案内の言語)です([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「理由」)。

## 詰め替えは、2回ある

ハンドラーの前後で、値は次のように形を変えます。

```mermaid
flowchart LR
  A["要求の JSON"] --> B["sendMessageJSON<br>httpapi"] --> C["SendMessageInput<br>inport"] --> U["ユースケース"]
  U --> D["MessageOutput<br>inport"] --> E["messageJSON<br>httpapi"] --> F["応答の JSON"]
```

`sendMessageJSON` と `SendMessageInput` の項目は、ほとんど同じです。1つにまとめないのは、知っていることが違うためです。

[httpapi/response.go の messageJSON](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L61-L68)

```go
// messageJSON は、端末へ渡すメッセージ。送信の完了、履歴、配信で、同じ形を使う。
type messageJSON struct {
	ConversationID string `json:"conversationId"`
	Position       int64  `json:"position"`
	SenderID       string `json:"senderId"`
	SentAt         string `json:"sentAt"`
	Body           string `json:"body"`
}
```

JSON の項目の名前は、HTTP の都合です。`inport.MessageOutput` に `json:"…"` を書くと、入力ポートが通信の形を持つことになります(解釈)。日時の表し方も同じです。`MessageOutput` の日時は `time.Time` で、`messageJSON` では文字列です。「ミリ秒まで、末尾は Z」と決めるのはハンドラーです。

同じ `messageJSON` を、送信の完了、履歴、配信の3つで使います。形を決める場所が1つなので、クライアントはどれで届いても同じように読めます。

### ドメインの型を見せない理由

出力側のアダプターは `domain.Message` をそのまま受け取ります。ハンドラーにだけ見せないのは、**ハンドラーには、ドメインの値を作り直す仕事がない**からです(ADR-0001「開発者の確認が要る点」)。

見せると、`domain.NewBody` も呼べてしまいます。型の参照は許して規則の呼び出しだけを禁じる、という区別は `import` の検査ではできません(ADR-0001「検討した代替案」)。そこで、パッケージごと見せないことにしました。詰め替えのコードは、そのために払う費用です。

## エラーを、応答に変える

入力ポートが返すエラーは、拒否と失敗に分かれます。振り分ける `writePortError` は[前に見ました](04-ports.md#拒否と失敗を分ける)。拒否の理由から応答を決める部分は、対応表のような1つの関数です。

[httpapi/response.go の rejectionResponse](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L132-L182)

```go
// rejectionResponse は、拒否の理由に対応する、状態コードと、符号を返す。
func rejectionResponse(reason inport.Reason) (status int, code string, ok bool) {
	switch reason {
	case inport.ReasonCrossOrigin:
		return http.StatusForbidden, codeForbidden, true
	case inport.ReasonUnreadable:
		return http.StatusBadRequest, codeUnreadable, true
	case inport.ReasonLoginRequired:
		return http.StatusUnauthorized, codeLoginRequired, true
	// …(略)
	case inport.ReasonNotFound:
		return http.StatusNotFound, codeNotFound, true
	default:
		return 0, "", false
```

ユースケースは「見つからない」と言い、ハンドラーが「HTTP では 404」と訳します。状態コードは通信の言葉なので、ユースケースには出てきません。

`default` に落ちるのは、理由を加えたのに、この表に書き足さなかった場合です。ハンドラーは拒否として返さず、失敗(500)として記録します。意味の分からない応答を返すより、気付ける形にしています(解釈)。

ハンドラーが自分で記録するのは、このような**ハンドラーの中で起きた失敗だけ**です。ユースケースの失敗は、ユースケースがすでに記録しています。

## Cookie は、ユースケースの結果に従う

ログインのハンドラーです。

[httpapi/session.go の login](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/session.go#L44-L50)

```go
	out, err := h.cfg.Login.Execute(r.Context(), inport.LoginInput{Caller: caller(r), Contact: in.Contact, Secret: in.Secret})
	if err != nil {
		h.writePortError(w, r, operation, err)
		return
	}
	setSessionCookie(w, out.Token, out.ExpiresAt)
	h.writeJSON(w, r, operation, toProfileJSON(out.User))
```

資格を作るのも、期限を決めるのもユースケースです。ハンドラーは、渡された値を Cookie という入れ物に入れるだけです。ユースケースの側は、それが Cookie で運ばれることを知りません。

逆向きも同じです。Cookie から取り出した値は、形も確かめずに `Caller.Token` に詰めます([ADR-0010](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0010-login-state-credential.md)「決定」)。

ログアウトで Cookie を消すのは、成功したときだけです。「ログインしていない」という拒否でも消すと、古い画面から届いた要求の応答が、別の画面で新しくログインした Cookie を消すことがあります。

## 配信の接続も、ハンドラー

WebSocket の接続は長く続きます。それでも層の役割は変わりません。`stream` も、読み取り、詰めて、入力ポートを呼びます。

[httpapi/stream.go の stream](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L37-L55)

```go
	sink := newStreamSink()
	out, unsubscribe, err := h.cfg.Subscribe.Execute(r.Context(), inport.SubscribeInput{Caller: caller(r)}, sink)
	if err != nil {
		h.writePortError(w, r, operation, err)
		return
	}
	defer unsubscribe()

	// ライブラリの、別の出所の検査は、既定のまま使う。
	handshake := &handshakeWriter{w: w, header: make(http.Header)}
	conn, err := websocket.Accept(handshake, r, nil)
	if err != nil {
		h.rejectHandshake(w, r, operation, handshake, err)
		return
	}
	// 終わり方に依らず、接続を閉じる。
	defer func() { _ = conn.CloseNow() }()

	h.serveStream(r, conn, sink, out.ExpiresAt)
```

違うのは、`sink` という**自分の側の口**を渡すことです。届ける内容ができると、ユースケースがこの口を呼びます。2つの口の関係は[ポートの資料](04-ports.md#端末へ届ける口が2つある)で説明しました。

順序にも意味があります。宛先としての登録(`Subscribe`)が先で、接続の受け付け(`websocket.Accept`)が後です。逆にすると、接続できてから登録するまでの間に届いたメッセージを逃します(ADR-0003「理由」)。

### 口は、待たせない

[httpapi/stream.go の Deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L174-L187)

```go
// Deliver は、届ける内容を、待ち行列に入れる。待たない。
func (s *streamSink) Deliver(out inport.DeliveryOutput) {
	s.mu.Lock()
	defer s.mu.Unlock()
	if s.ended {
		return
	}
	select {
	case s.queue <- out:
	default:
		s.ended = true
		close(s.overflow)
	}
}
```

`select` に `default` があるので、待ち行列がいっぱいでも止まりません。いっぱいになった接続は、あふれた印を付けて閉じます。通信の遅い1人のために、送信した人を待たせないためです([ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md)「決定」)。

WebSocket に書き込むのは、接続ごとに動く別の goroutine です。詳しくは [WebSocket による配信](../03-server/03-websocket.md) で扱います。

### 期限の時点に閉じるのは、判定ではないのか

ハンドラーは、`Subscribe` が返した期限になると接続を閉じます。時計を見ているので、判定に見えます。

ADR-0011 は、判定には当たらないと整理しています([ADR-0011](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0011-delivery-stop-on-login-invalidation.md)「開発者の確認が要る点」)。

| 仕事 | 担当 |
|---|---|
| 期限を決める | ユースケース |
| 期限を過ぎたら届けない | ユースケース(包んだ口が、届けるたびに確かめる) |
| 渡された時点まで待って、接続を閉じる | ハンドラー |

ハンドラーが閉じるのは、メッセージが届かない間にも、画面をログインの表示に替えるためです。閉じるのが少し遅れても、期限を過ぎた端末にメッセージが届くことはありません。

## 入力ポートを呼ばない応答

`httpapi` には、入力ポートを呼ばずに答える経路が2つあります。

- **画面のファイルの配布**([static.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/static.go))。ファイルを渡すだけで、ほかのアダプターには届きません。ADR-0001 は、ユースケースを通さなくてよいと明記しています。
- **定めのない `/api/` の経路**。404 を返します。

飛ばし禁止は「ユースケースを通らずに、ほかのアダプターへ到達すること」を禁じる規則です。どちらも到達していないので、反しません。

## 時間で動くアダプター: schedule

期限を過ぎた申し込みやログイン状態は、誰も要求を送らない間にも消します。きっかけは時計です。

[schedule/schedule.go の Run](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/schedule/schedule.go#L29-L41)

```go
// Run は、始めた時と、以後、間隔ごとに呼ぶ。ctx が終わると、戻る。
func (p *Purger) Run(ctx context.Context) {
	ticker := time.NewTicker(p.cfg.Interval)
	defer ticker.Stop()
	for ctx.Err() == nil {
		// 失敗は、ユースケースが、記録している。次の回に、もう1度呼ぶ。
		_ = p.cfg.PurgeExpired.Execute(ctx, inport.PurgeExpiredInput{})
		select {
		case <-ctx.Done():
		case <-ticker.C:
		}
	}
}
```

HTTP とは似ていませんが、やっていることは同じです。**外のきっかけを受けて、入力ポートを呼ぶ**だけです。何を消すか、いつの時点を基準にするかは、`PurgeExpired` が決めます。間隔は組み立てが渡します。

`Execute` のエラーを捨てているのは、ユースケースが記録を済ませているためです。次の回にもう一度呼ぶので、やり直しも要りません。

置き場所の候補は3つありました(観察記録 [O-10](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-10))。

| 候補 | 判断 |
|---|---|
| 入力側のアダプターとして、パッケージを加える | 採った |
| 起動点(`cmd/server`)の中で、時間を計って呼ぶ | 組み立てに処理を書かない、という決まりに触れる |
| ハンドラー(`httpapi`)の中で呼ぶ | 採らなかった |

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| ハンドラーがユースケースの型を直接 `import` する | 依存が、出力ポートとドメインにまで及ぶ | ADR-0001「検討した代替案」 |
| ハンドラーが、項目の不足や識別子の形も拒否する | 仕様が定める判定の順と合わなくなる | ADR-0003「検討した代替案」 |
| ハンドラーが先に入力ポートでログインを確かめ、それから本体を読む | 1つの要求でユースケースを2回呼ぶ。先に確かめることを検査できない | 同上 |
| Web フレームワークを使う | フレームワークの型が、ハンドラーの外へ漏れやすい | ADR-0001「検討した代替案」 |
| ハンドラーが、出来事を記録する | 利用者が誰か、拒否の内訳が何かを、ハンドラーは知らない | 観察記録 [O-11](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-11) |

## つまずきやすい点

- **`h.cfg.Login` はユースケースではない。** 型は `inport.Login` です。エディターで定義へ移動すると、インターフェイスに着きます。実装は `usecase` にあります。
- **`httpapi` に新しいインターフェイスを作らない。** 自分のパッケージに `type messageFinder interface{…}` を書き、組み立てで `pgstore` を渡すと、`import` の検査を通ったまま飛ばせてしまいます。ハンドラーが使うインターフェイスは `inport` のものだけ、と決めています(ADR-0001「帰結」)。
- **`reason != 0` は「拒否あり」。** `inport.Reason` のゼロ値は、どの理由でもありません。`readSendMessage` は、読めたときに 0 を返します。
- **`defer unsubscribe()` の位置。** 登録が成功した直後に書いてあります。この後の接続の受け付けに失敗しても、登録は解除されます。

## 確認問題

**問1.** 空の本文は必ず断られるので、`httpapi` の中で `*in.Body == ""` を確かめ、`ReasonBodyEmpty` で断るようにしました。検査は通ります。何が問題ですか。

<details>
<summary>答え</summary>

`domain` を `import` していないので、検査は止めません。しかし、判定の順が変わります。ログインしていない人の要求にも「本文が空」と答えるようになり、AUTH-03 に反します。

規則も2か所に分かれます。MSG-04 は空白だけの本文も空として扱いますが、`== ""` はそれを見逃します。ハンドラーの判定は、読み取れるかどうかだけにします。

</details>

**問2.** `schedule` が `outport.Accounts` を受け取り、`DeleteExpiredApplications` を直接呼ぶようにしたいと考えました。何が止めますか。通ったとすると、何が抜けますか。

<details>
<summary>答え</summary>

go-arch-lint が止めます。`schedule` が `import` してよいのは `inport` だけです。

抜けるのは `PurgeExpired` の手順です。どの時刻を基準にするか、1つが失敗しても残りを続けること、失敗を記録することが、ユースケースの外へ出ます。

</details>

**問3.** 同じ機能を、HTTP ではなくコマンドラインからも使えるようにします。何を加え、何が変わりませんか。

<details>
<summary>答え</summary>

加えるのは、次のものです(解釈)。

- 入力側のアダプターのパッケージを1つ。引数を読み、`inport` のデータ構造に詰めて呼び、結果を文字で表示します
- 組み立てで、そのアダプターに入力ポートを渡すコード
- go-arch-lint の設定への割り当て。割り当てのないパッケージは違反になります

`inport`、`usecase`、`domain`、出力側のアダプターは変わりません。入力ポートに HTTP の言葉が出てこないためです。

</details>

## 次に読む資料

[保管のアダプター](07-outbound-adapter-pgstore.md)

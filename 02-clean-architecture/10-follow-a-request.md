# 要求を追って、全層を通して読む

## この資料で分かること

- 1通のメッセージが、どのファイルのどの関数を通って相手の画面に届くか
- 同じ値が、層を越えるたびにどんな型に変わるか
- パスワードを変えると、別の端末の画面が閉じるまでに何が起こるか
- 知らない処理を、自分で追うときの順序

先に読む資料: [組み立て](09-composition-root.md)

## この資料の読み方

ここまでの資料は、層を1つずつ見てきました。この資料では、2つの操作を端から端まで追います。新しい考え方は出てきません。ばらばらに見てきた部品を、1本の道につなぎます。

前に説明したコードは、引用せずにリンクだけを置きます。ca-chat-app のコードを横に開いて読んでください。

| 流れ | 見どころ |
|---|---|
| (a) メッセージの送信と配信 | 外から入った要求が、別の人の画面へ出ていく |
| (b) パスワードの変更 | 1つの操作が6つの出力ポートを使い、別の端末の接続を終わらせる |

## (a) メッセージの送信と配信

**場面。** アリスとボブは、前にやり取りをしたことがあります。ボブはアプリを開いています。アリスが「こんにちは」と送ります。

### 通る場所

| # | 層 | 場所 | すること |
|---|---|---|---|
| 1 | 入力側 | [handler.go の New](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L60-L92) | `POST /api/messages` を `sendMessage` に割り当てる |
| 2 | 入力側 | [origin.go の api](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/origin.go#L34-L42) など | ほかのサイトからの要求でないかを確かめる |
| 3 | 入力側 | [operations.go の sendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/operations.go#L32-L53) | 本体を読み、入力ポートを呼ぶ |
| 4 | ユースケース | [send_message.go の Execute](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L38-L93) | 以降の手順を進める |
| 5 | ユースケース | [common.go の authenticate](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/common.go#L25-L35) | 送信者がアリスだと決める |
| 6 | 出力側 | [sessions.go の FindSession](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L51-L64) | ログイン状態を引く |
| 7 | ドメイン | [body.go の NewBody](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L27-L51) | 本文を検証する |
| 8 | ユースケース | [common.go の findJoinedConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/common.go#L121-L138) | アリスが参加者かを確かめる |
| 9 | 出力側 | [pgstore.go の Find](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L217-L227) | 会話を引く |
| 10 | 出力側 | [pgstore.go の Save](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L234-L280) | 順序を割り当てて保管する |
| 11 | 出力側 | [memdelivery.go の Deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery.go#L54-L67) | 2人に結び付いた口を探して呼ぶ |
| 12 | ユースケース | [subscribe.go の Deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/subscribe.go#L62-L70) | 期限を確かめ、詰め替える |
| 13 | 入力側 | [stream.go の Deliver](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L175-L187) | ボブの接続の待ち行列に入れる |
| 14 | 入力側 | [stream.go の writeDeliveries](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L123-L146) | WebSocket に書き込む |
| 15 | 入力側 | [response.go の writeJSON](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L266-L273) | アリスに完了を返す |

層の列を上から読むと、入力側、ユースケース、出力側の間を何度も行き来しています。一方、`import` はどの行でも内側を向いたままです([呼び出しの向きと依存の向き](02-layers-and-packages.md#呼び出しの向きと依存の向き))。

### 1〜3: 要求を受ける

ハンドラーです。[プロフィールの編集](06-inbound-adapters.md#ハンドラーの形)と同じ形をしています。

[httpapi/operations.go の sendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/operations.go#L31-L53)

```go
// sendMessage は、送信の要求を受ける(MSG-05)。
func (h *Handler) sendMessage(w http.ResponseWriter, r *http.Request) {
	const operation = "送信"
	in, reason := readSendMessage(w, r)
	if reason != 0 {
		h.reject(w, reason)
		return
	}

	out, err := h.cfg.SendMessage.Execute(r.Context(), inport.SendMessageInput{
		Caller:         caller(r),
		ConversationID: in.ConversationID,
		Partner:        in.Partner,
		PartnerID:      in.PartnerID,
		SendID:         in.SendID,
		Body:           in.Body,
	})
	if err != nil {
		h.writePortError(w, r, operation, err)
		return
	}
	h.writeJSON(w, r, operation, toMessageJSON(out))
}
```

本文が長すぎないか、アリスが会話の参加者か、といった判断はありません。読めた値を `inport.SendMessageInput` に詰めて渡すだけです。

### 4〜9: 誰が、何を、どこへ

[前半の手順](05-usecase.md#手順の共通形)で、送信者を決め、本文と送信の識別子を検証します。続きが、宛先を決める部分です。

[usecase/send_message.go の宛先と保管](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L67-L86)

```go
	var pair domain.Pair
	if hasPartner {
		// 相手を指定する形(MSG-06)。保管するのは、利用者を識別する値であり、引いた後に、識別名が替わっても、
		// 届く相手は、変わらない(ADR-0014)。
		if pair, err = findSpecifiedPartner(ctx, u.accounts, op, *in.Partner, *in.PartnerID); err != nil {
			return inport.MessageOutput{}, err
		}
	} else {
		// 会話を指定する形。会話は、消えないため、引いてから保管するまでの間に、判定は、変わらない。
		conv, err := findJoinedConversation(ctx, u.store, op, *in.ConversationID)
		if err != nil {
			return inport.MessageOutput{}, err
		}
		pair = conv.Pair
	}

	msg, created, err := u.store.Save(ctx, pair, domain.Draft{Sender: op.actor, SendID: sendID, Body: body, SentAt: sentAt})
	if err != nil {
		return inport.MessageOutput{}, op.fail("メッセージを保管できなかった", err)
	}
```

送り方は2つあります。相手を指定する形(最初の1通)と、会話を指定する形です。今回は後者なので、`else` に入ります。

どちらの道も、`pair`(2人の組)という同じ値に行き着きます。[2人の組](03-domain.md#2人の組)は順序を持たないので、`Save` は、どちらの形で指定されたかも、どちらが送ったかも気にせずに会話を探せます。

コメントの「会話は、消えないため」にも注目してください。引いてから保管するまでの間に割り込まれても困らない理由を、書き残しています。

### 10: 保管する

`Save` の中身は[保管のアダプターの資料](07-outbound-adapter-pgstore.md#確定の範囲)で見ました。この流れ全体で発行される SQL を、順に並べると次のようになります。

| 文 | すること | トランザクション |
|---|---|---|
| [selectSession](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L33) | ログイン状態を引く | — |
| [selectConversationByID](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L67) | 会話を引く | — |
| [insertConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L69-L72) | 会話を入れる。すでにあるので、何もしない | `Save` の中 |
| [lockConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L74-L75) | 会話の行をロックする | 同上 |
| [insertMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L77-L83) | 順序を決めて、メッセージを入れる | 同上 |

前の2つは判定のための読み取り、後の3つは保管です。ユースケースの手順の切れ目と、トランザクションの切れ目が一致しています。

### 11〜14: ボブの画面へ

保管できたら、ユースケースが[配信を頼みます](05-usecase.md#手順の共通形)。宛先は「アリスとボブ」で、接続の数は知りません。

ここから先は、ボブが接続したときに登録した口をたどります。`memdelivery` が口を見つけ、ユースケースの包みが期限を確かめ、ハンドラーの口が待ち行列に入れます。ここまでは、アリスの要求を処理している goroutine の仕事です。

WebSocket に書くのは、ボブの接続ごとに動いている別の goroutine です。

[httpapi/stream.go の writeDeliveries](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L122-L146)

```go
// writeDeliveries は、待ち行列の内容を、1件ずつ、テキストで書き込む。stop が閉じるか、ctx が終わるか、書き込みに失敗すると、戻る。
func writeDeliveries(ctx context.Context, conn *websocket.Conn, queue <-chan inport.DeliveryOutput, stop <-chan struct{}) {
	for {
		select {
		case <-ctx.Done():
			return
		case <-stop:
			return
		case out := <-queue:
			// 両方が揃っていた場合に、終わりを優先する。
			select {
			case <-stop:
				return
			default:
			}
			data, err := json.Marshal(deliveryJSON{ParticipantIDs: out.Participants, Message: toMessageJSON(out.Message)})
			if err != nil {
				return
			}
			if err := conn.Write(ctx, websocket.MessageText, data); err != nil {
				return
			}
		}
	}
}
```

待ち行列が、2つの goroutine の境目です。ボブの通信が遅くても、止まるのはこの関数だけで、アリスの要求は先へ進みます。

### 15: アリスへ返す

`Execute` が返した値を、ハンドラーが JSON にします。アリスの画面には、同じメッセージが2つの道で届くことになります。送信の応答と、配信です。宛先に送信者も含めているのは、アリスが別の端末でもアプリを開いているかもしれないからです(MSG-13)。

どちらが先に着くかは決まっていません。クライアントは、会話の識別子と順序で同じメッセージだと見分け、1回だけ表示します(MSG-19)。

### 本文は、8つの形で運ばれる

「こんにちは」という文字列が、どんな型で運ばれたかを並べます。

| 場所 | 型 | 変わる理由 |
|---|---|---|
| 要求の本体 | JSON | 通信の形 |
| `sendMessageJSON` | `*string` | 項目がないことを `nil` で表す |
| `inport.SendMessageInput` | `*string` | 通信の形から切り離す。まだ検証していない |
| `domain.Draft` | `domain.Body` | 検証を通った |
| SQL の引数 | `string` | 保管先に渡すために取り出す |
| `domain.Message` | `domain.Body` | 保管できた |
| `inport.MessageOutput` | `string` | 入力側にドメインの型を見せない |
| `messageJSON` | `string` | JSON の項目の名前が付く |

中身は一度も変わっていません。変わったのは、**その場所で何が分かっているか**です。手間に見合うかどうかは[得たものと払ったもの](13-tradeoffs.md#詰め替えの手間)で考えます。

### うまくいかないとき

同じ道を、途中で降りる場合です。

| 起きたこと | 降りる場所 | 応答 | 保管 | 配信 |
|---|---|---|---|---|
| 本体の JSON が壊れている | 3 | 400 `unreadable` | しない | しない |
| Cookie がない、期限を過ぎた | 5 | 401 `login_required` | しない | しない |
| データベースにつながらない | 6 | 500 `internal` | しない | しない |
| 本文が2,001文字ある | 7 | 422 `body_too_long` | しない | しない |
| 参加していない会話を指定した | 8 | 404 `not_found` | しない | しない |
| 応答が届かず、同じ送信を送り直した | 10 | 200。最初のメッセージ | 新たにはしない | しない |
| ボブがアプリを開いていない | 11 | 200 | する | アリスにだけ届く |

降りる場所が早いほど、後ろの部品は動きません。配信は保管の後なので、**保管していないメッセージが画面に出ることはありません**。

最後の行は失敗ではありません。ボブは次に開いたときに、保管された履歴から読みます。

## (b) パスワードの変更から、接続の終了まで

**場面。** アリスは、PC とスマートフォンの両方でアプリを開いています。PC の画面でパスワードを変えます。スマートフォンの画面は、ログインの表示に替わります(AUTH-36、AUTH-26)。盗まれた端末を締め出せるようにするためです(解釈)。

### 全体の流れ

```mermaid
sequenceDiagram
  participant PC as アリスの PC
  participant H as httpapi
  participant U as ChangeSecret
  participant A as pgstore
  participant M as memdelivery
  participant SP as アリスの<br>スマートフォン
  PC->>H: PUT /api/secret
  H->>U: Execute
  U->>A: FindSession
  Note over U: 入力を判定し<br>試行を1回数える
  U->>A: FindSecretByID
  Note over U: 現在の値を照合し<br>新しい値を計算する
  U->>A: ChangeSecret
  A-->>U: 置き換えた。<br>除いたログイン状態は<br>スマートフォンの1件
  U->>M: Terminate(ログイン状態)
  M->>U: 包んだ口の Terminate
  U->>H: 接続の口の Terminate
  U-->>H: nil
  H-->>PC: 200
  H-->>SP: 符号 4001 で閉じる
```

図では、計数(`memlimit`)、計算(`secrethash`)、記録(`eventlog`)を省きました。最後の2行の前後は決まっていません。接続を閉じるのは別の goroutine だからです。

### 判定の順を読む

ハンドラーの [changeSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/secret.go#L53-L66) は、ここでも詰めて呼ぶだけです。判定は、ユースケースに上から順に並んでいます。

[usecase/change_secret.go の判定](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/change_secret.go#L40-L58)

```go
	session, err := authenticate(ctx, u.sessions, op, in.Token)
	if err != nil {
		return err
	}
	secret, err := domain.NewSecret(valueOrEmpty(in.New))
	if err != nil {
		return rejectNewSecret(err)
	}
	if in.Current == nil {
		return reject(inport.ReasonInvalidInput)
	}
	if *in.Current == valueOrEmpty(in.New) {
		return reject(inport.ReasonSecretUnchanged)
	}
	attempts := currentSecretAttempts(session.User)
	if !u.limiter.CountAttempt(now, attempts) {
		op.record(outport.EventSecretChangeBlocked)
		return reject(inport.ReasonChangeBlocked)
	}
```

| 順 | 判定 | 使う部品 |
|---|---|---|
| 1 | ログインしているか(AUTH-03) | `Sessions` |
| 2 | 新しいパスワードの長さ、現在のパスワードの有無(AUTH-37) | ドメイン |
| 3 | 2つが同じ値でないか(AUTH-42) | — |
| 4 | 続けて間違えて、制限されていないか(AUTH-38) | `Limiter` |
| 5 | 現在のパスワードが正しいか(AUTH-39) | `Accounts`、`SecretHasher` |

軽い判定が先、重い判定が後に並んでいます。5はメモリを 19 MiB 使う計算なので、そこまで来る要求を、4で減らしておく効果もあります(解釈)。

### 照合して、置き換える

[usecase/change_secret.go の照合と置き換え](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/change_secret.go#L67-L91)

```go
		current, found, err := u.accounts.FindSecretByID(ctx, session.User)
		if err != nil {
			return op.fail("保管した秘密を引けなかった", err)
		}
		if !found {
			return op.fail("保管した秘密を引けなかった", errUserMissing)
		}
		match, err := u.hasher.Verify(ctx, current, *in.Current)
		if err != nil {
			return op.fail("認証に用いる秘密を照合できなかった", err)
		}
		if !match {
			op.record(outport.EventSecretChangeFailed)
			return reject(inport.ReasonCurrentSecretWrong)
		}
		// 計算は、保管した秘密に依らない。やり直しでは、行わない。
		if replacement == (domain.StoredSecret{}) {
			if replacement, err = u.hasher.Hash(ctx, secret); err != nil {
				return op.fail("認証に用いる秘密を計算できなかった", err)
			}
		}
		result, err := u.accounts.ChangeSecret(ctx, session.User, session.ID, current, replacement)
		if err != nil {
			return op.fail("秘密を置き換えられなかった", err)
		}
```

出力ポートの呼び出しが、4回続きます。保管先から今の値を読み、計算の部品で照合し、新しい値を計算し、保管先で置き換えます。ユースケースがしているのは、**順序を決めることと、結果を見て次を選ぶこと**です。計算の方法も、SQL も出てきません。

全体が繰り返しの中にある理由と、置き換えた後の処理は[ユースケースの資料](05-usecase.md#判定と書き込みの間に割り込まれたら)で、SQL の側は[保管のアダプターの資料](07-outbound-adapter-pgstore.md#1と2-パスワードの変更)で見ました。

`result.Removed` が、次へつながる鍵です。`pgstore` は、ほかの端末のログイン状態を消し、**消したものの識別子**を返します。ここでは、スマートフォンの1件です。

### スマートフォンの接続を探す

ユースケースは、消えたログイン状態ごとに `Terminate` を呼びます。

[memdelivery/memdelivery.go の Terminate](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/memdelivery/memdelivery.go#L69-L84)

```go
// Terminate は、session に結び付いた口を、すべて除いてから、それぞれに、終わりを伝える。
func (r *Registry) Terminate(session domain.SessionID) {
	r.mu.Lock()
	var targets []outport.MessageSink
	for id, reg := range r.registrations {
		if reg.session == session {
			targets = append(targets, reg.sink)
			delete(r.registrations, id)
		}
	}
	r.mu.Unlock()

	for _, sink := range targets {
		sink.Terminate()
	}
}
```

登録を先に除き、ロックを放してから伝えます。除いた後に届いたメッセージは、もうこの口には渡りません。

`pgstore` は接続のことを知らず、`memdelivery` はなぜ終わらせるのかを知りません。2つを結び付けているのは、`ChangeSecret` の数行だけです。

### 接続を閉じる

伝わる道は、メッセージの配信と同じです。包みの [Terminate](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/subscribe.go#L73) を通り、ハンドラーの口に着きます。

[httpapi/stream.go の Terminate](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L189-L199)

```go
// Terminate は、ログイン状態の終わりを、接続を扱う処理に知らせる。待たない。
func (s *streamSink) Terminate() {
	s.mu.Lock()
	defer s.mu.Unlock()
	// 先に、あふれていた場合は、接続は、既に閉じられる。
	if s.ended {
		return
	}
	s.ended = true
	close(s.terminated)
}
```

口は、チャネルを1つ閉じるだけです。接続を見張っている側が、それに気付きます。

[httpapi/stream.go の接続の見張り](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/stream.go#L96-L111)

```go
	select {
	case <-written:
	case <-sink.terminated:
		endSession(conn, stop)
	case <-expired.C:
		endSession(conn, stop)
	case <-sink.overflow:
		// 書き込みが進まない接続である。この端末への配信を、やめる(ADR-0005)。
		h.log.Warn("配信の待ち行列が、あふれたため、接続を閉じる", "source", source(r))
	case <-h.done:
	}
	// 書き込みの途中であっても、やめさせる。
	cancel()
	_ = conn.CloseNow()
	<-written
}
```

`select` は、並んだ出来事のうち、どれかが起こるまで待ちます。ログイン状態の終わりなら、符号 4001 を付けて閉じます。サーバーの停止や、待ち行列のあふれでは付けません。

クライアントは、この符号のときだけログインの表示に替えます([transport.ts の openStream](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L198-L200))。

### 1つの操作が、6つの出力ポートを使う

| 出力ポート | 使い方 |
|---|---|
| `Sessions` | 操作している人を決める |
| `Limiter` | 試行を数え、成功したら0に戻す |
| `Accounts` | 今の値を読み、置き換える |
| `SecretHasher` | 照合し、計算する |
| `Delivery` | ほかの端末の接続を終わらせる |
| `EventLog` | 変更したことを記録する |

6つの部品は、互いを知りません。飛ばし禁止がなければ、`pgstore` がログイン状態を消したついでに `memdelivery` を呼ぶ、という近道も書けます。その形では、「パスワードを変えると接続が閉じる」という振る舞いが、`ChangeSecret` を読んでも見つからなくなります。

## 2つの流れに共通すること

- **判断は、ユースケースに集まっている。** どちらの流れも、`Execute` を読めば、何をどの順で決めているかが分かります。
- **別の端末への道は、1本しかない。** メッセージも、終わりの知らせも、`memdelivery`、包み、ハンドラーの口の順に通ります。
- **後戻りできない処理ほど、後にある。** 判定、保管、ほかの端末への知らせ、の順です(解釈)。

## 自分で追うときの順序

ほかの操作も、同じ順で追えます。

1. **経路から始める。** [handler.go の New](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/handler.go#L60-L92) で、URL に当たるハンドラーを探す。
2. **入力ポートの名前で、ユースケースを開く。** 名前はそろっています。`inport.SendMessage` を実装するのは `usecase.SendMessage` で、ファイルは `send_message.go` です。18の操作すべてがこの規則です。
3. **`Execute` を上から読む。** コメントに、判定の順が書いてあります。
4. **出力ポートは、まず約束を読む。** [outport.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go) のコメントだけで足りることが多く、SQL まで降りなくて済みます。
5. **実装を知りたければ、組み立てを見る。** どのポートに何を渡しているかは、[app.go の New](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L57-L95) と [main.go の serve](../../../../ca-chat-app/blob/v0.1.0/server/cmd/server/main.go#L55-L112) にあります。

コメントにある項目のIDも手掛かりになります。たとえば `MSG-13` で検索すると、配信に関わる箇所が、層をまたいで見つかります。

## つまずきやすい点

- **「定義へ移動」は、インターフェイスで止まる。** `u.store.Save` の定義は `outport.MessageStore` です。実装へ行くには、エディターの「実装へ移動」を使うか、上の5の方法で探します。
- **`Deliver` が3つある。** `memdelivery` の `Registry`、ユースケースの包み、`httpapi` の `streamSink` です。`Terminate` も同じ3つの型にあります。どの層にいるかを、ファイルの場所で確かめてください。
- **送信の成功は、記録に出ない。** 記録する出来事は CMN-12 が定めていて、送信の成功は入っていません。パスワードの変更は記録します。動かして確かめるときは、ログではなく画面を見ます。
- **`nil` が返っても、接続はまだ閉じていないことがある。** `Terminate` は知らせるだけです。閉じる処理は、並行に進みます。

## 確認問題

**問1.** ログインしていない人が、2,001文字の本文を送りました。応答は何ですか。同じ人が、途中で切れた JSON を送ると、どうなりますか。

<details>
<summary>答え</summary>

1つ目は 401 `login_required` です。本文の検証(7)より、ログインの確認(5)が先にあるためです。

2つ目は 400 `unreadable` です。読み取れない要求は、ハンドラー(3)がユースケースを呼ばずに断ります。

</details>

**問2.** アリスが PC とスマートフォンでアプリを開いて、PC からボブに送りました。ボブは開いていません。`memdelivery` の `Deliver` と、ハンドラーの口の `Deliver` は、それぞれ何回呼ばれますか。

<details>
<summary>答え</summary>

`memdelivery` の `Deliver` は1回です。ユースケースは、宛先の2人を1度に渡します。

ハンドラーの口の `Deliver` は2回です。アリスの PC とスマートフォンの接続が、1つずつ口を登録しているためです。ボブの口は登録されていません。

</details>

**問3.** (b) で、`u.delivery.Terminate` の呼び出しを、`u.accounts.ChangeSecret` の前に移しました。どんなことが起こりえますか。

<details>
<summary>答え</summary>

まず、どのログイン状態を終わらせるかが分かりません。消した一覧は、`ChangeSecret` の結果だからです。

仮に分かったとしても、置き換えに失敗したときに、パスワードは元のまま、接続だけが閉じます。また、置き換えが終わる前にスマートフォンでアプリを開き直すと、ログイン状態がまだ有効なので、新しい口が登録されて残ります。

</details>

## 次に読む資料

[構造を検査で守る](11-enforcing-structure.md)

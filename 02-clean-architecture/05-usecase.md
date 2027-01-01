# ユースケース

## この資料で分かること

- 1つのユースケースが、どんな部品でできているか
- 18のユースケースに共通する手順の形と、そこから外れるもの
- 時計と乱数を、外から受け取る理由
- 判定してから書き込むまでの間に、別の要求が割り込んだときの扱い
- 応答の後も続ける処理(メールの送信)の書き方

先に読む資料: [入力ポートと出力ポート](04-ports.md)

## 1つの操作に、1つの型

ユースケースは、操作ごとの手順です。`usecase` パッケージでは、操作ごとに型を1つ作り、入力ポートを1つ実装します。

[usecase/send_message.go の SendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L13-L28)

```go
// SendMessage は、メッセージを送信する(MSG-05)。inport.SendMessage を実装する。
type SendMessage struct {
	sessions outport.Sessions
	accounts outport.Accounts
	store    outport.MessageStore
	delivery outport.Delivery
	log      outport.EventLog
	now      func() time.Time
}

var _ inport.SendMessage = (*SendMessage)(nil)

// NewSendMessage は、SendMessage を作る。now は、現在の時刻を返す関数である。
func NewSendMessage(sessions outport.Sessions, accounts outport.Accounts, store outport.MessageStore, delivery outport.Delivery, log outport.EventLog, now func() time.Time) *SendMessage {
	return &SendMessage{sessions: sessions, accounts: accounts, store: store, delivery: delivery, log: log, now: now}
}
```

構造体の項目を見ると、この操作が何に頼っているかが分かります。送信は、ログイン状態、利用者、会話とメッセージ、配信、記録、時計を使います。パスワードの計算やメールは使いません。

項目の型は、すべて出力ポートか関数です。具体的な部品は、作る時に外から渡されます。これを依存の注入と呼びます。渡す側は[組み立て](02-layers-and-packages.md#7つの層)です。

## 手順の共通形

多くのユースケースは、次の順で進みます。

```mermaid
flowchart TD
  A["1. 時刻を取り<br>記録の入れ物を<br>作る"] --> B["2. 利用者を<br>確かめる"]
  B --> C["3. 入力を判定する"]
  C --> D["4. 保管した<br>データを読み<br>判定する"]
  D --> E["5. 保管する"]
  E --> F["6. 配信や<br>記録をする"]
  F --> G["7. 結果を<br>詰め替えて返す"]
```

`SendMessage` の前半で確かめます。

[usecase/send_message.go の Execute の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L38-L65)

```go
func (u *SendMessage) Execute(ctx context.Context, in inport.SendMessageInput) (inport.MessageOutput, error) {
	now := u.now()
	sentAt := now.UTC().Truncate(time.Millisecond)
	op := &operation{log: u.log, name: "send_message", at: now, source: in.Source}

	if _, err := authenticate(ctx, u.sessions, op, in.Token); err != nil {
		return inport.MessageOutput{}, err
	}

	// MSG-09: 本文があれば、検証する。本文がないことは、送信の形の誤り(MSG-10)である。
	var body domain.Body
	if in.Body != nil {
		var err error
		if body, err = domain.NewBody(*in.Body); err != nil {
			return inport.MessageOutput{}, reject(bodyReason(err))
		}
	}

	// MSG-10: 会話と相手の、一方だけがある。相手の指定は、識別名と、相手を識別する値の、両方がある。本文がある。
	// 送信の識別子があり、形式が正しい。
	hasPartner := in.Partner != nil || in.PartnerID != nil
	if (in.ConversationID != nil) == hasPartner || (in.Partner == nil) != (in.PartnerID == nil) || in.Body == nil || in.SendID == nil {
		return inport.MessageOutput{}, reject(inport.ReasonInvalidInput)
	}
	sendID, err := domain.ParseSendID(*in.SendID)
	if err != nil {
		return inport.MessageOutput{}, reject(inport.ReasonInvalidInput)
	}
```

手順1から3に当たります。`bodyReason` は、ドメインのエラーを拒否の理由に置き換える小さな関数です。ドメインは「長すぎる」という事実を返し、ユースケースが「だから断る」と決めます。

続きは、会話か相手を引いて参加者かを確かめ(手順4)、`Save` で保管します(手順5)。最後に配信します。

[usecase/send_message.go の配信と結果](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L87-L92)

```go
	if created {
		// 宛先は、届ける時点の、会話の参加者である(MSG-13)。送信者を含む。
		conv := domain.Conversation{ID: msg.Conversation, Pair: pair}
		u.delivery.Deliver([]domain.UserID{pair.Low(), pair.High()}, conv, msg)
	}
	return toOutput(msg), nil
```

保管が先、配信が後です。逆にすると、保管に失敗したメッセージが画面に出てしまいます。

### 判定の順は、仕様の一部

どの `Execute` にも「判定の順は……である」というコメントがあります。順を変えると、応答が変わるためです。

ログインの確認は、入力の判定より先です。逆にすると、ログインしていない人にも「本文が長すぎる」などの判定の結果が返ります。AUTH-03 は、ログインしていない要求を、どれも同じ応答で断ると定めています。

### 記録の入れ物: operation

手順の最初に作る `op` は、記録に共通する値(操作の名前、時刻、送信元、利用者)をまとめたものです。

[usecase/operation.go の record と fail](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/operation.go#L31-L41)

```go
// record は、出来事を記録する。
func (o *operation) record(kind outport.EventKind) { o.log.Record(o.event(kind)) }

// fail は、処理の失敗を記録して、そのエラーを返す(CMN-07)。文面に、入力の値を含めない(CMN-04)。
func (o *operation) fail(what string, err error) error {
	failed := fmt.Errorf("usecase: %s: %w", what, err)
	event := o.event(outport.EventFailure)
	event.Err = failed
	o.log.Record(event)
	return failed
}
```

`return op.fail(…)` と書けば、記録と返却が1行で済みます。失敗を返すのに記録を忘れる、ということが起きにくくなります。

拒否のほうは、記録するものとしないものがあります。ログイン状態による拒否や頻度の超過は記録し、「本文が長すぎる」は記録しません。何を記録するかは CMN-12 が定めています。

### 利用者の確認: authenticate

[usecase/common.go の authenticate](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/common.go#L25-L35)

```go
func authenticate(ctx context.Context, sessions outport.Sessions, op *operation, rawToken string) (domain.Session, error) {
	session, found, err := findSession(ctx, sessions, rawToken)
	if err != nil {
		return domain.Session{}, op.fail("ログイン状態を引けなかった", err)
	}
	if !found || session.ExpiredAt(op.at) {
		return domain.Session{}, op.requireLogin()
	}
	op.actor = session.User
	return session, nil
}
```

資格がない、形が正しくない、当たるログイン状態がない、期限を過ぎた。この4つを、同じ理由で拒否します。一方、データベースから引けなかった場合は拒否ではなく失敗です。「ログインしていない」とは言えないためです。

成功すると、`op.actor` に利用者が入ります。以降の手順は、要求の中の値ではなく `op.actor` を「操作している人」として使います。

ログインが要るユースケースは、どれもこの関数を最初に呼びます。呼び忘れを `import` の検査は見つけられません。テストが、操作ごとに「ログインしていない要求を、ほかの判定より先に断る」ことを確かめています([authenticate_test.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/authenticate_test.go) など)。

### 会話の参加者の確認

会話を指定する3つの操作(送信、履歴、一覧の1件分)は、もう1つの共通の関数を使います。

[usecase/common.go の findJoinedConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/common.go#L121-L138)

```go
func findJoinedConversation(ctx context.Context, store outport.MessageStore, op *operation, rawID string) (domain.Conversation, error) {
	denied := func() (domain.Conversation, error) {
		op.record(outport.EventConversationDenied)
		return domain.Conversation{}, reject(inport.ReasonNotFound)
	}
	id, err := domain.ParseConversationID(rawID)
	if err != nil {
		return denied()
	}
	conv, found, err := store.Find(ctx, id)
	if err != nil {
		return domain.Conversation{}, op.fail("会話を引けなかった", err)
	}
	if !found || !conv.Pair.Includes(op.actor) {
		return denied()
	}
	return conv, nil
}
```

層の役割が1つの関数に並んでいます。形の検証と「2人に含まれるか」はドメイン、会話を引くのは出力ポート、どう断るかを決めて記録するのがユースケースです。

## 時計と乱数は、外から受け取る

`now` は、ふつうの関数です。組み立てが、標準ライブラリの時計を渡します。

[app/app.go の時計と乱数](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L64-L65)

```go
	// 時刻には、標準の時計を、資格には、暗号に使える乱数を使う。
	now, random := time.Now, rand.Reader
```

理由はテストです。本物の時計を使うと、「30日で無効になる」ことを確かめるのに30日かかります。関数で受け取れば、テストは好きな時刻を返せます。乱数も同じで、`io.Reader` で受け取れば、決まった値の資格を作れます。

どちらも出力ポートにはしていません。関数と `io.Reader` で足りるので、インターフェイスを増やさずに済みます(解釈)。決めたことは[アーキテクチャ概要](../../../../ca-chat-app/blob/v0.1.0/docs/architecture.md)「境界要素と、決まり」にあります。

**時刻は、操作の最初に1度だけ取ります。** 期限の判定、計数、保管、記録が、すべて同じ時刻を使います。途中で取り直すと、「期限前」と判定した直後に「期限後」になるような食い違いが起こります。

1つだけ、後から時計を読む場所があります。`Subscribe` が包んだ口は、メッセージを**届ける時**に時計を読みます。届けるのは登録の何日も後かもしれず、操作の最初の時刻では期限を判定できないためです。

## 判定と書き込みの間に、割り込まれたら

ユースケースは、読む、判定する、書き込む、の順に進みます。サーバーは複数の要求を同時に処理するので、読んでから書き込むまでの間に、別の要求がデータを変えることがあります。

ca-chat-app の答えは、[ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md)「決定」にあります。

- 規則の判定は、先に読んだ値で、ユースケースが行う。
- 書き込む時に、判定の前提が崩れていないかだけを、保管の操作が確かめる。
- 崩れていたら、何も書き込まずに、種類で知らせる。ユースケースが次の動きを決める。

パスワードの変更(`ChangeSecret`)では、現在のパスワードを照合してから、新しい値に置き換えます。置き換えるときに、照合に使った値(`current`)も渡します。

[usecase/change_secret.go の置き換え](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/change_secret.go#L88-L109)

```go
		result, err := u.accounts.ChangeSecret(ctx, session.User, session.ID, current, replacement)
		if err != nil {
			return op.fail("秘密を置き換えられなかった", err)
		}
		switch result.Result {
		case outport.SecretReplaced:
			// 置き換えとは、ともに確定しない(ADR-0014「帰結」)。
			u.limiter.Clear(attempts.Key)
			for _, removed := range result.Removed {
				u.delivery.Terminate(removed)
			}
			op.record(outport.EventSecretChanged)
			return nil
		case outport.SecretTargetGone:
			// ログイン状態を確かめた後に、同じ端末でのログインなどが、先に完了した。
			return op.requireLogin()
		case outport.SecretStale:
		default:
			return op.fail("秘密の置き換えの結果を、読めなかった", errUnknownResult)
		}
	}
	return op.fail("秘密を置き換えられなかった", errSecretKeepsChanging)
```

`SecretStale` は「保管している値が、渡された `current` と違う」という結果です。Go の `switch` は、次の `case` に自動では進みません。`SecretStale` では何もせずに `switch` を抜け、外側の繰り返しの先頭に戻って、利用者の確認からやり直します。回数の上限は3回です。

割り込まれたときの動きは、操作によって違います。

| 結果 | 動き | 例 |
|---|---|---|
| 前提が崩れたので、断る | 先に処理された要求の後に届いたものとして扱う | `CompleteRegistration`、`ConfirmContactChange`、`EditProfile`、`Login` |
| 読み直して、やり直す | もう一度読んで判定する | `ChangeSecret`、`CompleteReset`(保管したパスワードが変わっていた場合) |
| 何もなかったように成功で返す | 利用者がいない場合と同じ結果にする | `ApplyReset` |

トランザクションを開いたまま照合する方法もありますが、採りませんでした。照合の計算は時間がかかり、その間データベースの接続を持ち続けるためです(ADR-0014「理由」)。

`Clear` と `Terminate` は、置き換えとは別の操作です。置き換えた直後にサーバーが止まると、この2つは行われません。ただし、計数も口もサーバーのメモリにあるので、一緒に消えます(ADR-0014「帰結」)。

## 応答の後も続ける処理

メールの送信は遅いことがあります。次の3つのユースケースは、送信を要求の処理から切り離し、終わりを待たずに応答します。

[usecase/detached.go の Detached](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/detached.go#L12-L24)

```go
type Detached struct {
	running sync.WaitGroup
}

// Go は、task を、並行に動かし、待たずに戻る。task には、ctx から、中断だけを外した文脈を渡す。
// 要求が終わった後と、中断された後も、続けさせるためである。失敗は、task が、記録する。
func (d *Detached) Go(ctx context.Context, task func(ctx context.Context)) {
	ctx = context.WithoutCancel(ctx)
	d.running.Go(func() { task(ctx) })
}

// Wait は、それまでに始めた処理が、すべて終わるまで待つ。
func (d *Detached) Wait() { d.running.Wait() }
```

`ctx` は、要求が終わると中断されます。そのまま渡すと、応答を返したとたんに送信も止まります。`context.WithoutCancel` は、元が中断されても中断されない文脈を返します([context「WithoutCancel」](https://pkg.go.dev/context#WithoutCancel)。2027-01-01 に確認)。`WaitGroup.Go` は、関数を新しい goroutine で動かし、終わりを数えます([sync「WaitGroup.Go」](https://pkg.go.dev/sync#WaitGroup.Go)。2027-01-01 に確認)。サーバーが止まる時は `Wait` で終わりを待ちます。

切り離す理由は、速さではありません。

| ユースケース | 待たない理由 |
|---|---|
| `ApplyReset` | 利用者がいる時だけメールを送る。待つと、応答の遅さから利用者がいることが分かる(AC-9) |
| `ApplyContactChange` | 新しい連絡先が使われていない時だけ送る。理由は同じ |
| `CompleteReset` | 完了を知らせるメールは、他人に再設定された本人が気付くためのもの。要求の中で送ると、再設定した者が接続を切って止められる |

`ApplyRegistration` は切り離しません。登録済みでも未登録でもメールを送るので、送信の有無による時間の差がないためです。送れなかったことを応答で示す必要もあります(AUTH-08)。

[usecase/apply_reset.go の切り離し](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/apply_reset.go#L92-L98)

```go
	lang, link := domain.NoticeLanguage(in.Language), u.resetLink(token)
	u.detached.Go(ctx, func(ctx context.Context) {
		if err := u.notifier.SendReset(ctx, now, contact, lang, link, expiresAt); err != nil {
			_ = op.fail("再設定の案内を送れなかった", err)
		}
	})
	return nil
```

送信に失敗しても、応答はもう返しています。`op.fail` で記録だけして、エラーは捨てます。

切り離した処理が呼んでよいのは、メールの送信と記録だけです([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「帰結」)。保管と計数は、応答の前に済ませます。

## 18のユースケース

「確認」は `authenticate` を呼ぶか、「計数」は `Limiter` で何を数えるかを表します。

| ユースケース | 確認 | 計数 | 保管への書き込み | 後に続くこと |
|---|---|---|---|---|
| [ApplyRegistration](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/apply_registration.go) | — | 頻度 | 申し込みを保管 | メール(待つ) |
| [CompleteRegistration](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/complete_registration.go) | — | 頻度 | 利用者を作る | — |
| [Login](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/login.go) | — | 失敗 | ログイン状態を作る | 以前の接続を終わらせる |
| [Logout](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/logout.go) | 要る | — | ログイン状態を消す | 接続を終わらせる |
| [CurrentUser](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/current_user.go) | 要る | — | — | — |
| [ApplyReset](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/apply_reset.go) | — | 頻度 | 申し込みを保管 | メール(切り離す) |
| [CompleteReset](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/complete_reset.go) | — | 頻度 | パスワードを置き換える | 接続を終わらせる、メール(切り離す) |
| [ChangeSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/change_secret.go) | 要る | 失敗 | パスワードを置き換える | ほかの端末の接続を終わらせる |
| [EditProfile](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/edit_profile.go) | 要る | 頻度 | 識別名、表示名を置き換える | — |
| [ApplyContactChange](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/apply_contact_change.go) | 要る | 失敗と頻度 | 申し込みを保管するか、以前のものを消す | メール(切り離す) |
| [ConfirmContactChange](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/confirm_contact_change.go) | 要る | 頻度 | 連絡先を置き換える | — |
| [FindConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/find_conversation.go) | 要る | 頻度 | — | — |
| [ListConversations](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/list_conversations.go) | 要る | — | — | — |
| [ReadListedConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/read_listed_conversation.go) | 要る | — | — | — |
| [SendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go) | 要る | — | メッセージを保管 | 参加者へ配信 |
| [ReadHistory](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/read_history.go) | 要る | — | — | — |
| [Subscribe](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/subscribe.go) | 要る | — | — | 口を登録する |
| [PurgeExpired](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/purge_expired.go) | — | 古い記録を消す | 期限を過ぎたものを消す | — |

確認が要らない6つには、それぞれ理由があります。登録、ログイン、再設定の5つは、ログインしていない人が使うものです。`PurgeExpired` は時間で動くので、操作する利用者がいません。

形から外れるものを、いくつか取り上げます。

**`Login` は、失敗する前に数える。** パスワードを照合してから失敗を数えると、同時に届いた多数の要求が、どれも数えられる前に照合へ進みます。そこで、先に1回数え、ログイン状態を作れたら0に戻します。`ChangeSecret` と `ApplyContactChange` も先に数えます。

**`ApplyContactChange` は、どちらの道でも保管先に書き込む。** 新しい連絡先がすでに使われている場合も、以前の申し込みを消してから成功で返します。使われていることは、応答にも記録にも現れません。

**`Subscribe` は、登録の後にもう一度確かめる。** 確かめてから口を登録するまでの間にログアウトされると、終わらせる相手がまだいないので、口が残ってしまいます。登録した後に引き直し、ログイン状態が消えていれば登録を解除します([ADR-0011](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0011-delivery-stop-on-login-invalidation.md)「理由」)。

**`PurgeExpired` は、途中で失敗しても続ける。** 申し込み、ログイン状態、計数の記録を順に消し、1つが失敗しても残りを行います。消すのは整理のためです。期限を過ぎたものを断る判定は、使う時に別に行っています。

**`CurrentUser` は、ほとんど詰め替えだけ。** 利用者を確かめ、引いて返します。飛ばし禁止のために払う費用の例です。得失は `02-clean-architecture/13-tradeoffs.md` で扱います。

ほかの読むだけの4つ(`FindConversation`、`ListConversations`、`ReadListedConversation`、`ReadHistory`)は、手順5と6がありません。`FindConversation` だけが数えるのは、識別名を次々に試して利用者を探すことを抑えるためです(解釈)。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| トランザクションの中の処理を、ユースケースが関数で渡す | この形でなければ決められない判定がない。関数の中で呼んでよい操作を検査できない | ADR-0014「検討した代替案」 |
| 期限などの判定を、SQL に書く | 規則がドメインと SQL の2か所になる | 同上 |
| サーバーのメモリの中のロックで、割り込みを防ぐ | サーバーを複数にすると効かない | 同上 |
| 再設定の申し込みの保管も、切り離す | 続けて申し込むと、保管の順が入れ替わりうる | ADR-0013「検討した代替案」 |
| メールを、後で送るために溜めておく | 仕組みが増える。届かなければ申し込み直せる | 同上 |

## つまずきやすい点

- **`return nil` が、うまくいったとは限らない。** `ApplyReset` は、利用者がいなくても、保管に失敗しても `nil` を返します。違いを見せないことが仕様です(AUTH-28)。失敗は記録に残ります。
- **`if err != nil` の中で、`nil` を返すところがある。** `findSession` は、資格の形が正しくないとき、エラーではなく「見つからない」を返します。書き間違いではありません。
- **`authenticate` の戻り値を捨てていても、確認はしている。** `if _, err := authenticate(…)` は、`op.actor` に利用者が入れば足りる操作の書き方です。
- **共通の関数は、`usecase` の中にある。** `common.go` は、どこからでも使える道具箱ではありません。ユースケースどうしで共有する手順だけを置き、ほかの層からは使いません。
- **ユースケースは、ほかのユースケースを呼ばない。** 共通の手順は、`authenticate` のような関数にして共有しています。

## 確認問題

**問1.** `SendMessage` で、`created` が `false` のときに配信しないのはなぜですか。

<details>
<summary>答え</summary>

`false` は、同じ送信をすでに保管していたことを表します。応答が届かず、利用者が送り直した場合などです(MSG-08)。最初に保管した要求が配信を受け持つので、ここでもう一度配信すると、同じメッセージが2回届きます。

送信した端末には、最初に保管したメッセージを結果として返します。

</details>

**問2.** `ApplyReset` を速くするため、`SaveResetApplication` も `Detached` の中に移しました。何が起こりえますか。

<details>
<summary>答え</summary>

続けて2回申し込んだときに、保管の順が入れ替わることがあります。申し込みは利用者ごとに1つで、後から保管したものが残ります。順が入れ替わると、古い申し込みが残り、新しいメールのリンクが使えなくなります。

切り離した処理が保管の操作を呼ばないという決まりにも反します。

</details>

**問3.** フェーズ1には、ブロック(望まない相手とのやり取りを断つ機能)を加える予定があります。`v0.1.0` にはまだありません。`FindConversation` で「相手が自分をブロックしていたら断る」とすると、どの層に何を加えますか。断る理由は、何にしますか。

<details>
<summary>答え</summary>

ブロックしているかは、保管したデータを見ないと分かりません。加えるものの例です(解釈)。

- 出力ポート: ブロックの関係を尋ねる操作
- `pgstore`: その操作の実装
- ユースケース: 尋ねて断る手順と、判定の順

理由は、新しく作らずに `ReasonNotFound` を使います。[ユースケース記述](../../../../ca-chat-app/blob/v0.1.0/docs/use-cases.md)の UC-08 E1 が、ブロックされている場合も「見つからない」と同じ応答にすると定めているためです。そのため、入力ポートもハンドラーも変わりません。

</details>

## 次に読む資料

`02-clean-architecture/06-inbound-adapters.md`(準備中)

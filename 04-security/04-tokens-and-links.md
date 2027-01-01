# メールのリンクと一時的な資格

## この資料で分かること

- 登録、再設定、メールアドレスの変更で、リンクが果たす役割
- 資格を URL の `#` より後ろに置く理由
- 1度だけ、期限までしか使えないようにする方法
- リンクを他人に読まれた時に、どこまで被害が及ぶか

先に読む資料: [ログイン状態と Cookie](02-session-and-cookie.md)

ca-chat-app の文書では、システムが送るメールを「案内」、リンクを「行き先」と呼びます。

## リンクは、メールを読めることの証明

「`alice@example.com` は私のものです」と言われても、サーバーには確かめようがありません。そこで、推測できない値をそのアドレスへ送ります。同じ値を持って戻ってきたなら、届いたメールを読める人です。

ca-chat-app には、この形の手続きが3つあります。

| | 登録 | パスワードの再設定 | メールアドレスの変更 |
|---|---|---|---|
| 申し込む人 | 誰でも | 誰でも | ログインしている本人。今のパスワードも要る |
| リンクの形 | `#confirm=…` | `#reset=…` | `#contact=…` |
| 期限 | 24時間 | 1時間 | 1時間 |
| 完了に要るもの | 資格 | 資格 | 資格と、**本人のログイン状態** |
| 完了すると | 利用者ができる | パスワードが変わり、すべての端末がログアウトになる | メールアドレスが変わる |
| 項目 | AUTH-08〜11 | AUTH-28〜30 | AUTH-49〜51 |

再設定の期限が短いのは、読まれた時の被害が大きいためです(解釈)。登録のリンクを盗まれても、できるのは空のアカウントです。再設定のリンクを盗まれると、アカウントを乗っ取られます。

再設定の流れです。図の「断片」は、URL の `#` より後ろの部分です。

```mermaid
sequenceDiagram
  participant B as ブラウザ
  participant S as サーバー
  participant D as PostgreSQL
  participant M as メール
  B->>S: 再設定を申し込む<br>(メールアドレス)
  S->>D: 利用者、資格を計算した値、<br>期限を保管
  S-->>B: 送りました
  S->>M: リンク<br>(断片に資格)
  M-->>B: 利用者がリンクを開く
  B->>S: GET /<br>(断片は送られない)
  S-->>B: 画面のファイル
  Note over B: 資格を取り出し<br>アドレスから消す
  B->>S: 資格と新しいパスワード(POST)
  S->>D: 確かめて、置き換える
  S-->>B: 完了
```

## 資格の作り方と保管

作り方はログイン状態の資格と同じです。256ビットの乱数を作り、SHA-256 で計算した値だけを保管します([説明](02-session-and-cookie.md#資格を作る))。データベースを読めた人がいても、リンクは作れません。

表は、種類ごとに分かれています。

| 表 | 1件の単位 |
|---|---|
| `applications`(登録) | メールアドレスごと |
| `reset_applications`(再設定) | 利用者ごと |
| `contact_changes`(変更) | 利用者ごと |

**種類を取り違えても、通りません。** 登録のリンクの `confirm` を `reset` に書き換えて送っても、再設定の表に当たる行がないので断られます。リンクに書かれた種類は、クライアントが画面を選ぶためだけのものです。

**もう一度申し込むと、前のリンクは使えなくなります。** 単位ごとに1件しか持たず、上書きするためです。有効なリンクが何通も残ることがありません。

## 資格を、断片に置く

[usecase/apply_registration.go の confirmationLink](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/apply_registration.go#L96-L99)

```go
// confirmationLink は、登録を続ける画面を開く行き先を作る。資格は、断片に置く。サーバーへの要求に、現れない(ADR-0012)。
func (u *ApplyRegistration) confirmationLink(token domain.Token) string {
	return u.appURL + "#confirm=" + token.Reveal()
}
```

URL の `#` より後ろを、断片(フラグメント)と呼びます。もともとはページの中の位置を示すものです。**ブラウザは、断片をサーバーへ送りません**。

ふつうの作りなら、`/reset?token=…` のように `?` の後ろに置きます。両者を比べます。

| 資格が現れうる場所 | `?token=…` | `#reset=…` |
|---|---|---|
| サーバーに届く URL | 現れる | 現れない |
| サーバーや、途中の中継のアクセスログ | 残りうる | 残らない |
| ほかのサイトへ送られる `Referer` | 設定によっては現れる | 現れない |
| ブラウザの履歴 | 残りうる | 残りうる |
| 届いたメール | 残る | 残る |

規格では、要求の宛先から断片が除かれ([RFC 9110「7.1.」](https://www.rfc-editor.org/rfc/rfc9110#section-7.1))、`Referer` に断片を含めることも禁じられています(同「10.1.3.」。2027-01-02 に確認)。

下の2行は、断片でも防げません。期限と、1度きりであることで被害を抑えます。

OWASP の資料は、`?` の後ろに置く形で手順を説明し、`Referer` への漏れを別の設定で防ぐように勧めています([Forgot Password Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Forgot_Password_Cheat_Sheet.html)「URL Tokens」。2027-01-02 に確認)。サーバーで画面を組み立てる作りでは、断片は使えません。サーバーが資格を読めないためです。ca-chat-app は、ブラウザで動くプログラムが画面を作るので、断片を選べました(解釈)。

### 取り出して、すぐに消す

断片を読むのは、クライアントの起動の処理です。

[client/src/main.ts の takeLink](../../../../ca-chat-app/blob/v0.1.0/client/src/main.ts#L53-L60)

```ts
// takeLink は、断片から、案内の行き先の資格を読み取り、すぐに、アドレスから断片を除く(ADR-0012)。
function takeLink(): NoticeLink | null {
  const link = linkFrom(window.location.hash);
  if (link !== null) {
    window.history.replaceState(window.history.state, '', window.location.pathname + window.location.search);
  }
  return link;
}
```

`replaceState` は、ページを読み込み直さずに、アドレスの欄を書き換えます。資格が画面に出たままにならず、完了の後に読み込み直しても、使い終わった資格の画面に戻りません。

取り出した資格は、プログラムの変数にだけ置きます。`localStorage` には入れません([ADR-0012](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0012-confirmation-link-and-screen-switching.md)「決定」)。そのため、途中で画面を読み込み直すと資格が消えます。その時は、メールのリンクをもう一度開けば続けられます。完了するまで、資格は使えるままだからです。

メールアドレスの変更では、リンクを開いた時にログインしていないことがあります。クライアントは資格を持ったままログインを求め、ログインの後に確認の画面へ進みます。この間も、資格は変数の中だけです。

### 開いただけでは、何も起こらない

リンクを開くと、サーバーには `GET /` が届くだけです。資格が使われるのは、画面のボタンを押して `POST` が送られた時です。

この分け方は大切です。メールの安全性を調べる仕組みが、本人より先にリンクを開くことがあるためです。開いた時点で資格を使い切る作りでは、本人が開いた時にはもう無効になっています。OWASP の資料も、`GET` では資格を使えるまま残すことを求めています(同上)。

## リンクの先頭を、要求から作らない

`u.appURL` は、起動時に指定した値(`http://localhost:8080/`)です。

要求の `Host` から作れば、設定が1つ減ります。しかし `Host` は、送る側が自由に書けます。攻撃者がアリスのメールアドレスで再設定を申し込み、`Host: evil.example` と書いたとします。アリスに届く**本物のメール**に、`http://evil.example/#reset=…` というリンクが載ります。アリスが開けば、攻撃者のページが資格を手に入れます。

ca-chat-app では `Host` の確認が先にあるので、この要求はそもそも断られます。それでも、リンクの側でも要求を信じない作りにしています。

## 1度だけ、期限までしか使えない

登録の完了で、資格を確かめる箇所です。

[usecase/complete_registration.go の、資格の判定](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/complete_registration.go#L52-L70)

```go
	// AUTH-15
	token, err := domain.ParseToken(valueOrEmpty(in.Confirmation))
	if err != nil {
		return reject(inport.ReasonConfirmationInvalid)
	}
	application, found, err := u.accounts.FindApplication(ctx, token.Hash())
	if err != nil {
		return op.fail("申し込みを引けなかった", err)
	}
	if !found || application.ExpiredAt(now) {
		return reject(inport.ReasonConfirmationInvalid)
	}
	_, _, registered, err := u.accounts.FindByContact(ctx, application.Contact)
	if err != nil {
		return op.fail("連絡先の利用者を引けなかった", err)
	}
	if registered {
		return reject(inport.ReasonConfirmationInvalid)
	}
```

形が違う、見つからない、期限を過ぎた、そのメールアドレスはもう登録された。どれも同じ理由(`confirmation_invalid`)で断ります。「期限切れです」と分けて伝えると親切ですが、その資格が以前は本物だったことも伝わります。

**1度だけ**は、完了の時に行を消すことで守ります。同時に2回送られても、消せるのは片方だけです([1度きりの資格](../03-server/05-transactions-and-locking.md#1度きりの資格))。

**期限**は、使う時に必ず比べます。過ぎた行は10分ごとの掃除が消しますが、掃除は片付けであって、判定ではありません。掃除が遅れても、期限を過ぎた資格は使えません。

**断られても、資格は減りません。** 識別名が使われていた、パスワードが短すぎた、という理由で断られた時は、同じリンクのまま入力し直せます(AUTH-11、AUTH-30)。

## 再設定が終わった後

パスワードを置き換えた後に、4つのことを行います。

[usecase/complete_reset.go の finish](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/complete_reset.go#L103-L116)

```go
// finish は、置き換えた後に行うことを、行う。ログインの制限を終わらせ(AUTH-21)、除いたログイン状態の口を終わらせ(ADR-0011)、
// 記録してから、再設定の完了の案内を送る処理を、切り離す。要求を中断することで、案内を止められないようにするためである(ADR-0013)。
func (u *CompleteReset) finish(ctx context.Context, op *operation, reset domain.ResetApplication, removed []domain.SessionID, lang domain.Language) {
	u.limiter.Clear(loginAttemptsKey(reset.Contact.String()))
	for _, session := range removed {
		u.delivery.Terminate(session)
	}
	op.record(outport.EventSecretReset)
	u.detached.Go(ctx, func(ctx context.Context) {
		if err := u.notifier.SendResetCompleted(ctx, op.at, reset.Contact, lang); err != nil {
			_ = op.fail("再設定の完了の案内を送れなかった", err)
		}
	})
}
```

| すること | 理由 |
|---|---|
| ログインの失敗の数を、0に戻す | 忘れて何度も間違えた人が、再設定した後も締め出されないように |
| 開いている接続を終わらせる | ログイン状態は、置き換えと同時にすべて消した。届き続けるのも止める |
| 出来事を記録する | 後から調べられるように |
| 「再設定されました」とメールで知らせる | 本人に心当たりがなければ、乗っ取りに気付けるように |

ログインはさせません。新しいパスワードでログインし直してもらいます。すべてのログイン状態を無効にすること、完了をメールで知らせること、自動でログインさせないことは、どれも OWASP の資料の勧めと同じです(同上「User Resets Password」)。

資格を持つ人には、もう1つ分かることがあります。新しいパスワードが今のものと同じなら、断られるからです(AUTH-41)。ただし、違っていればその場で置き換わるので、試せるのは1つだけです。仕様は、これを承知のうえで受け入れています。

## メールアドレスの変更は、リンクだけでは完了しない

新しいアドレスを打ち間違えると、知らない人にリンクが届きます。その人が開いただけで変更が完了したら、どうなるでしょうか。アリスのアカウントのメールアドレスが、他人のものになります。そのアドレスで再設定を申し込めば、アカウントごと取られます。

そこで、完了にはアリスのログイン状態も求めます。保管先を引く文にも、利用者の条件が入っています。

[pgstore/contacts.go の selectContactChange](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/contacts.go#L33)

```go
	selectContactChange = `SELECT new_contact, expires_at FROM contact_changes WHERE user_id = $1 AND token_hash = $2`
```

ほかの人がログインして同じ資格を送っても、`user_id` が違うので当たりません。

申し込みの側では、今のパスワードを求めます。ログインしたまま離れた PC を他人が触っても、メールアドレスを変えられないようにするためです(解釈)。

残る危険も、仕様に書かれています。ログイン状態とパスワードの**両方**を得た人は、メールアドレスを自分のものに変えられます。その時、以前のアドレスには何も届きません(AUTH-51)。

## なぜこうしたか

出所は、どれも [ADR-0012](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0012-confirmation-link-and-screen-switching.md)「検討した代替案」です。

| 採らなかった案 | 理由 |
|---|---|
| 資格を、経路か `?` の後ろに置く | 要求の URL に現れ、途中の記録に残りうる |
| 完了まで、アドレスに断片を残す | 読み込み直しても続けられるが、資格がアドレスの欄に出続ける |
| 開いた時にサーバーが確かめ、Cookie に替える | 要求と、保管する状態が増える |
| 資格を `localStorage` に置く | 同じ出所で動くプログラムが読み書きできる |
| 経路を切り替えるライブラリを使う | アドレスから選ぶ画面は3つだけで、どれも断片から選べる |

## つまずきやすい点

- **サーバーのログに、リンクの資格は出ない。** 出ないのが正しい動きです。調べる時は、メールの画面(`http://127.0.0.1:8025`)で見てください。
- **前に届いたリンクが使えない。** もう一度申し込んでいませんか。有効なのは、最後に届いたものだけです。
- **読み込み直したら、ログインの画面になった。** 資格を変数にだけ持っているためです。メールのリンクを開き直してください。
- **アプリを開いたタブでリンクを開いても、ページは読み込み直されない。** 変わるのが断片だけだからです。クライアントは `hashchange` という知らせを受けて、画面を切り替えます。
- **断片は、画面のプログラムからは読める。** サーバーに送られないだけで、秘密の置き場所ではありません。すぐに消すのは、そのためでもあります(解釈)。

## 次に読む資料

「送りました」という応答は、アドレスが登録されていなくても同じです。なぜそうするのか、何回まで送れるのかを、[頻度の上限と、情報の漏れ](05-rate-limit-and-information-leak.md) で扱います。

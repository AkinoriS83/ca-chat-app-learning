# ログイン状態と Cookie

## この資料で分かること

- ログインした人を、次の要求でも見分ける仕組み
- 資格を、推測も盗み出しもしにくくする作り方と保管のしかた
- Cookie の属性が、それぞれ何を防いでいるか
- ログアウトやパスワードの変更で、確実に使えなくする方法

先に読む資料: [パスワードの保管](01-password-storage.md)、[利用者の確認: authenticate](../02-clean-architecture/05-usecase.md#利用者の確認-authenticate)

「Chromium で試した結果」と書いたものは、`v0.1.0` のサーバーを `http://localhost:8080` で動かし、Playwright 1.66.1 の Chromium で開いて、2027-01-02 に確かめたものです。

## 要求は、毎回はじめまして

HTTP の要求は、1つずつ独立しています。「さっきログインした人」という印は、どこにもありません。毎回パスワードを送らせれば分かりますが、ブラウザがパスワードを覚え続けることになり、1回ごとに重い計算も要ります。

そこで、ログインに成功した時に**推測できない値**を1つ渡し、以後はそれを添えてもらいます。ca-chat-app は、この値を**資格**、資格で示される状態を**ログイン状態**と呼びます。一般にはセッション ID とセッションです。

```mermaid
sequenceDiagram
  participant B as ブラウザ
  participant S as サーバー
  participant D as PostgreSQL
  B->>S: メールアドレスとパスワード
  S->>S: 照合し、資格を作る
  S->>D: 資格を計算した値、<br>利用者、期限を保管
  S-->>B: Set-Cookie: 資格
  Note over B: 画面のプログラムからは<br>読めない
  B->>S: 履歴を求める(Cookie: 資格)
  S->>S: 資格を計算する
  S->>D: 計算した値で引く
  D-->>S: 利用者と期限
  S-->>B: 履歴
```

ホテルのカードキーに似ています。カードには部屋番号も名前も書いてありません。フロントの台帳が「このカードは誰の、いつまで」を知っています。カードを無効にするには、台帳を書き換えるだけで済みます。

## 資格を作る

[domain/token.go の NewToken](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/token.go#L28-L35)

```go
// NewToken は、random から読んだ、256ビットの乱数で、資格を作る。random は、暗号に使える乱数の、読み取り元である。
func NewToken(random io.Reader) (Token, error) {
	var buf [tokenBytes]byte
	if _, err := io.ReadFull(random, buf[:]); err != nil {
		return Token{}, fmt.Errorf("domain: 資格のための乱数を、読めなかった: %w", err)
	}
	return Token{value: hex.EncodeToString(buf[:])}, nil
}
```

256ビットの乱数を、16進の64文字で表したものです。利用者の識別子も期限も入っていません。

`random` には、組み立てが `crypto/rand` を渡します。暗号に使える、予測できない乱数です。`math/rand` は、同じ種から同じ並びが出る作りなので、資格には使えません。

長さの目安として、OWASP の資料は64ビット以上を求め、作る時は128ビット以上、できれば160ビット以上を勧めています([Session Management Cheat Sheet](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html)「Session ID Entropy」「Server-Side Session Token Storage」。2027-01-02 に確認)。256ビットなら、1秒に1兆回試せる相手でも、総当たりは現実的ではありません。

この作り方は、メールのリンクに載せる資格でも同じです([メールのリンクと一時的な資格](04-tokens-and-links.md))。

## 保管するのは、計算した値だけ

[pgstore/sessions.go の sessions の表](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L14-L22)

```go
// ログイン状態の、表の定義。
const (
	createSessions = `
CREATE TABLE IF NOT EXISTS sessions (
  id         UUID PRIMARY KEY DEFAULT gen_random_uuid(),
  token_hash BYTEA NOT NULL,
  user_id    UUID NOT NULL REFERENCES users (id),
  expires_at TIMESTAMPTZ NOT NULL
)`
```

資格の項目がありません。あるのは `token_hash`、資格を SHA-256 で計算した値です。

[domain/token.go の Hash](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/token.go#L50-L51)

```go
// Hash は、資格から計算した値を返す。
func (t Token) Hash() TokenHash { return sha256.Sum256([]byte(t.value)) }
```

資格をそのまま保管していると、データベースやバックアップを読めた人が、それを Cookie に入れるだけで、その人になりすませます。計算した値からは資格を求められないので、漏れてもログインには使えません。

要求が来たら、届いた資格を同じように計算し、その値で引きます。

[pgstore/sessions.go の selectSession](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L33)

```go
	selectSession = `SELECT id, user_id, expires_at FROM sessions WHERE token_hash = $1`
```

### なぜ、SHA-256 でよいのか

[前の資料](01-password-storage.md)では、SHA-256 は速すぎるので使えないと説明しました。資格には使っています。違いは、元の値の作られ方です。

| | パスワード | 資格 |
|---|---|---|
| 誰が決めるか | 人 | 乱数 |
| ありそうな値を並べられるか | 並べられる | 並べられない。どの値も同じくらいありうる |
| 総当たりの数 | よくあるものから試せば、ずっと少ない | 2の256乗 |
| 計算する回数 | ログインのたび | **要求のたび** |
| 使う計算 | Argon2id(約22ミリ秒) | SHA-256(1ミリ秒よりずっと短い) |

遅い計算は、元の値が当てられやすいことを補うためのものです。当てようのない値には要りません。OWASP の資料も、この用途には速い計算で足りるとしています(同上「Server-Side Session Token Storage」)。

ソルトも要りません。資格は1つずつ違う乱数なので、同じ値になることがないためです。

## Cookie に入れて渡す

[httpapi/session.go の setSessionCookie](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/session.go#L23-L34)

```go
// setSessionCookie は、資格を、端末に持たせる。指定を、緩めない。環境によって、変えない(ADR-0010)。
func setSessionCookie(w http.ResponseWriter, token string, expiresAt time.Time) {
	http.SetCookie(w, &http.Cookie{
		Name:     sessionCookie,
		Value:    token,
		Path:     "/",
		Expires:  expiresAt,
		HttpOnly: true,
		Secure:   true,
		SameSite: http.SameSiteStrictMode,
	})
}
```

Cookie は、サーバーが `Set-Cookie` で渡し、ブラウザが以後の要求に自動で添える値です。クライアントのコードに、資格を扱う行は1つもありません。

属性は、どれも「添えてよい場面」や「触れてよい相手」を狭めるものです。

| 指定 | 効果 | 防ぐもの |
|---|---|---|
| `HttpOnly` | 画面のプログラムから読めない | 画面に紛れ込んだプログラムが、資格を外へ送ること |
| `Secure` | 暗号化された経路でだけ送る(`localhost` は例外) | 通信の途中で読まれること |
| `SameSite=Strict` | ほかのサイトがきっかけの要求に添えない | 知らないうちに操作させられること([次の資料](03-cross-origin-defense.md)) |
| `Path=/`、`Domain` なし | 渡したホストにだけ送る | ほかのサブドメインに送られること |
| `__Host-` で始まる名前 | 上の2行と `Secure` を満たさない Cookie を、ブラウザが受け取らない | サブドメインや暗号化されていない経路から、偽の Cookie を置かれること |
| `Expires` | その日時まで、ブラウザを閉じても残る | (守りではなく、使いやすさのため) |

出所は [RFC 6265bis の草案](https://httpwg.org/http-extensions/draft-ietf-httpbis-rfc6265bis.html)「4.1.2.」「4.1.3.」と、[MDN「Set-Cookie」](https://developer.mozilla.org/en-US/docs/Web/HTTP/Reference/Headers/Set-Cookie)です(2027-01-02 に確認)。

Chromium で試した結果、ログインした後の Cookie は次のとおりでした。

```text
name=__Host-chat-session  value=(64文字)  domain=localhost  path=/
expires=30日後  httpOnly=true  secure=true  sameSite=Strict
```

同じ画面で `document.cookie` を読むと、空の文字列が返りました。あるのに見えません。

### 開発環境でも、緩めない

`http://localhost` は暗号化されていません。それなら `Secure` は開発中だけ外すべきに見えますが、ca-chat-app は環境によって変えません。Chrome と Edge は、`localhost` に限って `Secure` の Cookie を受け取るためです([ADR-0010](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0010-login-state-credential.md)「理由」)。

「開発中だけ緩める設定」を作ると、本番で緩めたままにする失敗が起こりえます。設定がなければ、その失敗も起こりません。

### HttpOnly は、万能ではない

画面に悪いプログラムが入り込むと、資格を読めなくても、その画面から要求を送れます。Cookie はブラウザが添えるからです。`HttpOnly` が防ぐのは、**資格を持ち出して、別の場所で使い続けること**です。入り込ませない工夫は、[画面に埋め込まれないために](05-rate-limit-and-information-leak.md#入力をプログラムにしない)で扱います。

## 有効かどうかは、毎回サーバーが決める

要求のたびに、ユースケースの `authenticate` が保管先を引き、ログイン状態があることと、期限を過ぎていないことを確かめます([コード](../02-clean-architecture/05-usecase.md#利用者の確認-authenticate))。

Cookie にも期限がありますが、当てにしません。ブラウザの時計で決まるうえ、送る側はいくらでも書き換えられるためです。Cookie の期限は「もう要らないものを、ブラウザに片付けてもらう」ためのものです。

次の4つは、どれも同じ応答(401 `login_required`)になります(AUTH-03)。

- 資格がない
- 形が正しくない(64文字の、小文字の16進でない)
- 当たるログイン状態がない
- 期限を過ぎた

形が正しくない場合は、データベースに問い合わせずに終わります。大文字の16進も受け付けません。1つの資格に、書き方を1つしか許さないためです。

### 期限は30日で、延びない

使うたびに30日延ばす作りもよくあります。ca-chat-app は、最初のログインから30日で必ず切ります(AUTH-24)。使い続けている限り切れない作りでは、盗まれた資格も、使われている限り切れないためです(解釈)。

NIST の指針は、最も低い保証の水準で、再び認証を求めるまでの時間を30日以下にすることを勧め、操作のない時間による期限は必須としていません([SP 800-63B-4「2.1.3.」](https://pages.nist.gov/800-63-4/sp800-63b.html)。2027-01-02 に確認)。

## 無効にする

台帳から行を消せば、その時点から使えなくなります。

| きっかけ | 消すログイン状態 |
|---|---|
| ログアウト | その端末のもの |
| 同じ端末で、もう一度ログインした | 伴っていた以前のもの |
| パスワードを変更した | **操作した端末を除く**、その利用者のすべて |
| パスワードを再設定した | その利用者のすべて |
| 30日が過ぎた | 判定で断る。行は、後で掃除が消す |

パスワードを変えるのは、誰かに知られたと思った時かもしれません。ほかの端末を残すと、すでに入り込んでいる相手を追い出せません。再設定はログインせずに行う操作なので、残す端末を選ばず、すべて消します。

消した後は、開いている WebSocket の接続も閉じます。閉じないと、操作はできなくても、メッセージが届き続けます([パスワードの変更から、接続の終了まで](../02-clean-architecture/10-follow-a-request.md#b-パスワードの変更から接続の終了まで))。

**ログアウトは、Cookie を消すだけでは足りません。** ブラウザから消しても、写し取られた資格は使えるままです。ca-chat-app は、先に台帳から消し、成功した時に Cookie も消します。

パスワードの変更とログインがすれ違った時に、古いパスワードで作ったログイン状態が残らない仕組みは、[FOR SHARE](../03-server/05-transactions-and-locking.md#書き換えないが変えられたくない-for-share) で説明しました。

## ログインのたびに、新しい資格にする

[usecase/login.go の、ログイン状態を作る箇所](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/login.go#L109-L121)

```go
	token, err := domain.NewToken(u.random)
	if err != nil {
		return inport.LoginOutput{}, op.fail("ログイン状態を示す資格を作れなかった", err)
	}
	session, created, err := u.sessions.ReplaceSession(ctx, old, token.Hash(), user.ID, stored, now.Add(sessionLifetime))
	if err != nil {
		return inport.LoginOutput{}, op.fail("ログイン状態を保管できなかった", err)
	}
	if !created {
		// 照合した後に、秘密が、置き換えられた。以前の秘密での、照合の失敗として扱う(AUTH-40)。
		op.record(outport.EventLoginFailed)
		return inport.LoginOutput{}, reject(inport.ReasonLoginFailed)
	}
```

すでにログイン状態があっても、引き継がずに新しく作り、以前のもの(`old`)を消します。消すことと作ることは、1つのトランザクションで確定します。

引き継ぐ作りには、**セッション固定**という攻撃があります。攻撃者が自分の知っている資格を相手のブラウザに仕込み、相手がログインするのを待つものです。資格が変わらなければ、攻撃者の手元の値が、ログイン済みの資格になります。OWASP の資料は、認証の時に必ず作り直すことを求めています(同上「Renew the Session ID After Any Privilege Level Change」)。

ca-chat-app では、そもそも台帳にない値は受け付けません。ブラウザから届いた値を、新しいログイン状態の資格として採用する道がないので、二重に防いでいます。

## なぜこうしたか

出所は、どれも [ADR-0010](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0010-login-state-credential.md)「検討した代替案」です。

| 採らなかった案 | 理由 |
|---|---|
| 利用者と期限を資格に書き込み、署名で守る(JWT など) | すぐに無効にするには、無効にした資格を保管して引くことになり、問い合わせはなくならない。署名の鍵の管理も増える |
| ログイン状態をサーバーのメモリに置く | 再起動で全員がログアウトになる。複数のサーバーで共有できない |
| 資格をそのまま保管する | 保管データを読めた人が、そのまま使える |
| `localStorage` に置き、ヘッダーで送る | 画面のプログラムから読める。WebSocket の接続にはヘッダーを加えられない |
| `SameSite=Lax` | ほかのサイトのリンクから開く時にも Cookie が添えられるが、最初に取得するのは画面のファイルだけなので、要らない |

払うものは、要求ごとの1回の問い合わせです。索引を使って1行を引くだけなので、数十人の規模では支障がないと見ています(ADR-0010「理由」。計ってはいません)。

## つまずきやすい点

- **`SessionID` は資格ではない。** コードの `SessionID` は、表の `id` です。台帳の行を指す番号で、これを知られてもログインには使えません。配信の接続を終わらせる時などに、サーバーの中で使います。一般に「セッション ID」と呼ぶものは、コードでは `Token` です。
- **`http://127.0.0.1:8080` では開けない。** 受け付ける名前が `localhost` だけなので、403 になります([次の資料](03-cross-origin-defense.md#1-宛てた名前を確かめる))。
- **Cookie はポートを区別しない。** `localhost:8080` の Cookie は、`localhost` の別のポートで動くものにも送られます(RFC 6265bis の草案「8.5. Weak Confidentiality」)。メールを読む画面を `127.0.0.1:8025` で開くことにしているのは、このためです。
- **ほかのサイトのリンクから開いても、ログインしたままに見える。** 最初のページの取得には Cookie が付きません。しかし、開いた画面が自分で送る `GET /api/session` には付きます。Chromium で試した結果も、そのとおりでした。
- **「ログインしていない」と断られても、Cookie は消えない。** 消すのは、ログアウトに成功した時だけです([理由](../02-clean-architecture/06-inbound-adapters.md#cookie-はユースケースの結果に従う))。

## 次に読む資料

Cookie は、ブラウザが自動で添えます。便利さの裏返しで、ほかのサイトに悪用される道ができます。[別のサイトからの要求への防御](03-cross-origin-defense.md) で扱います。

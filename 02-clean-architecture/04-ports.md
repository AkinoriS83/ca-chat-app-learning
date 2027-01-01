# 入力ポートと出力ポート

## この資料で分かること

- 18の入力ポートと8つの出力ポートが、何を受け持つか
- 境界を越えるデータを、どんな形で運ぶか
- 「拒否」と「失敗」を、型でどう分けているか
- 出力ポートのコメントに書いた「操作の約束」の読み方
- 端末へ届ける口が、なぜ2つあるか

先に読む資料: [ドメイン](03-domain.md)

## 2つのポート

ポートは、ユースケースと外側の境界に置くインターフェイスです。呼び出しの向きで2つに分かれます。

| | 入力ポート(`inport`) | 出力ポート(`outport`) |
|---|---|---|
| 呼び出し | 外側 → ユースケース | ユースケース → 外側 |
| 実装する側 | ユースケース | 出力側のアダプター |
| 運ぶ値 | 文字列などの基本の型と、`inport` のデータ構造 | ドメインの型 |
| `import` するもの | なし | `domain` |
| ファイル | [inport.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go) | [outport.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go) |

運ぶ値の違いは、[前に見た決まり](02-layers-and-packages.md#なぜこの分け方にしたか)から来ています。入力側のアダプターにはドメインの型を見せず、出力側には見せます。

例外が1つずつあります。端末へ届ける口です。[最後の節](#端末へ届ける口が2つある)で扱います。

## 入力ポート

### 1つの操作に、1つのインターフェイス

[inport/inport.go の SendMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L87-L90)

```go
// SendMessage は、メッセージを送信する(MSG-05)。
type SendMessage interface {
	Execute(ctx context.Context, in SendMessageInput) (MessageOutput, error)
}
```

18の入力ポートは、どれも `Execute` を1つだけ持ちます。違うのは、入力と結果の型です。

| まとまり | 入力ポート |
|---|---|
| 登録とログイン | `ApplyRegistration`、`CompleteRegistration`、`Login`、`Logout`、`CurrentUser` |
| パスワードの再設定と変更 | `ApplyReset`、`CompleteReset`、`ChangeSecret` |
| プロフィールと連絡先 | `EditProfile`、`ApplyContactChange`、`ConfirmContactChange` |
| 会話とメッセージ | `FindConversation`、`ListConversations`、`ReadListedConversation`、`SendMessage`、`ReadHistory`、`Subscribe` |
| 時間で動くもの | `PurgeExpired` |

一覧は、そのまま「このシステムに何をさせられるか」の目次になります(解釈)。17は `httpapi` が、`PurgeExpired` は `schedule` が呼びます。

### 入力は、確かめていない文字列

[inport/inport.go の SendMessageInput](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L261-L271)

```go
// SendMessageInput は、SendMessage の入力。nil は、指定がないことを表す(MSG-10)。
type SendMessageInput struct {
	Caller
	ConversationID *string
	// Partner は、相手の識別名。
	Partner *string
	// PartnerID は、相手を識別する値。形式は、確かめていない。
	PartnerID *string
	SendID    *string
	Body      *string
}
```

読み取ってほしいことが3つあります。

**`string` ではなく `*string` である。** 「本文の項目がない」と「本文が空文字である」を分けるためです。前者は送信の形の誤り(MSG-10)、後者は空の本文(MSG-04)で、応答が違います。`string` だと、どちらも `""` になって区別できません。

**「形式は、確かめていない」と書いてある。** ハンドラーは、読み取った値をそのまま詰めます。確かめるのはユースケースです。

**送信者の項目がない。** メッセージの送信者は、要求に伴うログイン状態から決めます(AUTH-02)。他人になりすます値を渡す場所が、そもそもありません。

先頭の `Caller` は、多くの入力に共通する部分です。

[inport/inport.go の Caller](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L112-L118)

```go
// Caller は、要求に伴うもの。
type Caller struct {
	// Token は、ログイン状態を示す資格。ない場合は、空である。形式は、確かめていない(AUTH-03)。
	Token string
	// Source は、送信元。頻度の上限を数える単位と、記録に使う(CMN-11、CMN-12)。
	Source string
}
```

`Token` は HTTP では Cookie から、`Source` は接続の相手のアドレスから取ります。しかし `inport` には、Cookie という言葉もアドレスという言葉も出てきません。通信の形を知っているのは `httpapi` だけです。

構造体の名前だけを書く形は、Go の埋め込みです。`in.Token` のように、`Caller` の項目を直接読めます。

### 空の入力にも、型がある

`PurgeExpired` は入力を必要としません。それでも `PurgeExpiredInput` という空の構造体を受け取ります。

これは ADR-0001 の決まりです。入力ポートのメソッドは、引数か戻り値に `inport` が定義する型を必ず含めます。Go のインターフェイスは、メソッドの形が合えば自動的に満たされます。もし形が `Execute(ctx) error` だけなら、`inport` を `import` しない型も、気付かないうちに満たせてしまいます。`inport` の型を含めておくと、実装する側に必ず `import` が現れ、検査で見つけられます。

### 拒否と失敗を分ける

`Execute` が返すエラーには、2種類あります。

| | 拒否 | 失敗 |
|---|---|---|
| 意味 | 決まりに従って断った | 処理を終えられなかった |
| 例 | 本文が長すぎる、会話が見つからない | データベースにつながらない |
| 型 | `inport.Rejection` | それ以外のすべての `error` |
| HTTP の状態コード | 400番台 | 500 |

[inport/inport.go の Rejection](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L390-L398)

```go
// Rejection は、拒否を表すエラー。口が返す、ほかのエラーは、すべて、処理の失敗である(CMN-07)。
type Rejection struct {
	Reason Reason
	// Profile は、ReasonProfileInvalid の場合にだけ、入る。
	Profile ProfileErrors
}

// Error は、拒否であることだけを示す。入力の値を含めない(CMN-04)。
func (r Rejection) Error() string { return "要求を、拒否した" }
```

ハンドラーは、型を見て振り分けます。

[httpapi/response.go の writePortError](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/response.go#L198-L207)

```go
func (h *Handler) writePortError(w http.ResponseWriter, r *http.Request, operation string, err error) {
	var rejection inport.Rejection
	if !errors.As(err, &rejection) {
		writeErrorCode(w, http.StatusInternalServerError, codeInternal)
		return
	}
	if !writeRejection(w, rejection) {
		h.fail(w, r, operation, errUnknownReason)
	}
}
```

`errors.As` は、エラーが指定した型かどうかを調べ、そうなら値を取り出します。拒否でなければ、理由を問わず 500 です。データベースのエラーの文面が応答に混ざることはありません。

### 同じ応答にする拒否は、理由も1つにする

`Reason` は23種類あります。分け方には意図があります。

たとえば、会話を指定する要求は、次のどの場合も「見つからない」と応答します(CNV-06)。

- その会話が存在しない
- 存在するが、参加者ではない
- 会話の識別子の形が正しくない

2番目だけ違う応答にすると、「その会話は存在する」ことが他人に分かります。そこで、理由も `ReasonNotFound` の1つにしています。ハンドラーは、どの場合だったかを知りません。応答を書き分けたくても、書き分けられません。

ログインの失敗(`ReasonLoginFailed`)も同じです。「その連絡先の利用者はいない」と「パスワードが違う」を分けません。

ドメインのエラーをそのまま返さないのも、決まりの1つです(ADR-0001「帰結」)。`error` は何でも入る型なので、`domain.ErrBodyTooLong` を返してもコンパイルは通ります。しかし、それでは、ハンドラーから見えないはずのドメインの値が境界を越えてしまいます。

## 出力ポート

出力ポートは8つです。操作の数は、メソッドの数です。

| 出力ポート | 操作 | 受け持つこと | 実装 |
|---|---|---|---|
| `MessageStore` | 6 | 会話とメッセージの保管 | `pgstore` |
| `Accounts` | 19 | 利用者と、3種類の申し込みの保管 | `pgstore` |
| `Sessions` | 4 | ログイン状態の保管 | `pgstore` |
| `Delivery` | 3 | 配信の宛先の保持と、配信 | `memdelivery` |
| `SecretHasher` | 2 | パスワードの計算と照合 | `secrethash` |
| `Notifier` | 5 | メールの送信 | `smtpnotice` |
| `Limiter` | 4 | 頻度と失敗の計数 | `memlimit` |
| `EventLog` | 1 | 出来事の記録 | `eventlog` |

技術の名前ではなく、ユースケースが頼みたいことの名前が付いています。`Notifier` に「SMTP」は出てきません。

### 操作の約束

インターフェイスが決めるのは、引数と戻り値の型だけです。それだけでは足りないことを、コメントに書いています。ca-chat-app は、これを「操作の約束」と呼びます。

[outport/outport.go の Save の約束](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L23-L32)

```go
	// Save は、pair の2人の間の会話に、メッセージを保管する。
	//
	//   - 1つのトランザクションで行う。失敗した場合は、会話も、メッセージも、残さない。
	//   - 2人の間に、会話がなければ、成立させて、識別子を割り当てる。同じ2人の会話は、同時の保管でも、1つである(CNV-05)。
	//   - Position は、会話ごとの、1 から始まる連番とし、保管した順に、1ずつ増える。同時の保管でも、重複しない(MSG-07)。
	//   - SentAt は、draft の値を、そのまま保管する。
	//   - 同じ送信者の、同じ送信の識別子のメッセージを、既に保管していた場合(同時の要求を含む)は、新たに保管せず、
	//     会話も成立させず、最初に保管したメッセージを返し、created を false にする(MSG-08)。
	//     この判定は、送信者と、送信の識別子だけで行う(pair と、本文が、先の保管と異なっていても、同じ送信として扱う)。
	Save(ctx context.Context, pair domain.Pair, draft domain.Draft) (msg domain.Message, created bool, err error)
```

ユースケースを書く人は、この約束だけを頼りにします。`pgstore` を書く人は、この約束を実現します。

コンパイラーは約束を確かめられません。確かめるのは、アダプターのテストです。`outport.go` の冒頭は、約束を変えるときにアダプターのテストも変えるよう求めています。

### 操作の形は、手順に合わせる

`Save` は「1行を書き込む」操作ではありません。会話を作り、順序を割り当て、送り直しを見分けるところまで、1つの操作にしています。登録の完了も同じです。

[outport/outport.go の CompleteRegistration](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L101-L109)

```go
	// CompleteRegistration は、申し込みを除き、その連絡先の利用者を作る。
	//
	//   - 1つのトランザクションで行う。RegistrationCompleted のほかの結果と、失敗では、何も変えない(申し込みは、残る)。
	//   - 申し込みが、ない場合は、RegistrationApplicationGone を返す。同じ資格による、同時の要求のうち、
	//     利用者を作れるのは、1つである(AUTH-11)。
	//   - 連絡先が、利用者に使われている場合は、RegistrationContactTaken を、識別名が、使われている場合は、
	//     RegistrationHandleTaken を返す。両方に当たる場合は、RegistrationContactTaken である(AUTH-15、AUTH-17)。
	//   - 期限と、入力は、確かめない(ユースケースが、先に判定する)。
	CompleteRegistration(ctx context.Context, token domain.TokenHash, handle domain.Handle, name domain.DisplayName, secret domain.StoredSecret) (RegistrationResult, error)
```

「申し込みを消す」と「利用者を作る」を別の操作にすると、途中で止まったときに片方だけが残ります。まとめて成功するか、まとめて何もしないかのどちらかにするには、トランザクションが要ります。トランザクションは保管先の都合なので、ユースケースには見せません。そのため、まとめて確定したい読み書きは、出力ポートの1つの操作にします(ADR-0001「決定」)。

最後の行も大事です。期限と入力は**確かめない**と約束しています。規則による判定はユースケースの仕事です。保管の操作が確かめてよいのは、次の3つだけです([ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md)「決定」)。

1. 判定の前提にした対象が、まだあること(申し込みが使われていない、など)
2. 判定に使った内容が、読んだ時から変わっていないこと(パスワードと連絡先)
3. 重複を許さない制約

どれも、ユースケースが判定してから書き込むまでの間に、別の要求が割り込んだことを見つけるためのものです。

### 満たさなかった結果は、エラーではなく種類で返す

[outport/outport.go の RegistrationResult](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L231-L243)

```go
// RegistrationResult は、Accounts.CompleteRegistration の結果。ゼロ値は、どの結果でもない(エラーとともに返す)。
type RegistrationResult int

const (
	// RegistrationCompleted は、利用者を作った。
	RegistrationCompleted RegistrationResult = iota + 1
	// RegistrationApplicationGone は、資格に当たる申し込みが、ない。
	RegistrationApplicationGone
	// RegistrationContactTaken は、申し込みの連絡先が、利用者に使われている。
	RegistrationContactTaken
	// RegistrationHandleTaken は、識別名が、利用者に使われている。
	RegistrationHandleTaken
)
```

出力ポートの `error` は、処理の失敗だけに使います。「識別名が使われていた」は、起こりうる結果の1つなので、種類で返します。利用者にどう断るかは、ユースケースが種類を見て決めます。アダプターは「拒否の理由」を知りません。

`iota + 1` で始めているので、ゼロ値はどの結果にも当たりません。結果を入れ忘れると、成功ではなく「定めていない結果」として失敗になります。

### ほかの出力ポートの見どころ

**`Limiter` は、時計も上限も持たない。** 時刻、期間、回数はユースケースが毎回渡します。「1時間に20回」は規則で、アダプターの仕事は数えることだけだからです(ADR-0014「決定」)。`Limiter` は2種類の数え方を持ちます。`Allow` は頻度の上限、`CountAttempt` は連続した失敗です。

**`Notifier` は、文面を受け取らない。** ユースケースが渡すのは、案内の種類(メソッド)、宛先、言語、リンクなどです。文面はアダプターが作ります([ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「決定」)。「何を知らせるか」と「どう書くか」を分けています。

**`SecretHasher` の `Verify` は、相手がいなくても計算する。** 保管した値がゼロ値でも、同じ条件の計算を1回行ってから `false` を返す約束です。計算を省くと応答が速くなり、その連絡先の利用者がいないことが時間から分かるためです(AUTH-22)。

**時計と乱数の出力ポートはない。** ユースケースは、関数と読み取り元を直接受け取ります。[次の資料](05-usecase.md#時計と乱数は外から受け取る)で説明します。

## 端末へ届ける口が、2つある

即時の配信では、ふだんと逆に、中から外の端末へ値を届けます。そのための小さなインターフェイスを、ca-chat-app は「口」と呼び、入力ポートと出力ポートに1つずつ置いています。

入力ポートの側の口です。

[inport/inport.go の DeliverySink](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L102-L110)

```go
// DeliverySink は、入力ポートが定義する、端末へ届ける口。ハンドラーが、配信の接続ごとに実装する。
// どの操作も、呼び出した側を、待たせない。
type DeliverySink interface {
	// Deliver は、届ける内容を、端末へ渡す。
	Deliver(out DeliveryOutput)

	// Terminate は、ログイン状態が無効になり、以後、届けないことを伝える(AUTH-26)。
	Terminate()
}
```

出力ポートの側の口です。

[outport/outport.go の MessageSink](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L57-L64)

```go
// MessageSink は、出力ポートが定義する、端末へ届ける口。ユースケースが実装する。どの操作も、呼び出した側を、待たせない。
type MessageSink interface {
	// Deliver は、会話(参加者を含む)と、メッセージを、端末へ渡す(MSG-13)。
	Deliver(conv domain.Conversation, msg domain.Message)

	// Terminate は、口が結び付いたログイン状態の、終わりを伝える(AUTH-26)。1つの口に、1度だけ呼ばれる。
	Terminate()
}
```

| | `inport.DeliverySink` | `outport.MessageSink` |
|---|---|---|
| 実装する側 | ハンドラー(`httpapi`) | ユースケース(`Subscribe` が包む) |
| 呼ぶ側 | ユースケース | `memdelivery` |
| 受け取る値 | 端末へ渡すデータ構造 | ドメインの型 |
| 知っていること | WebSocket の接続 | ログイン状態の期限 |

2つに分けた理由と、包む部分のコードは、[層とパッケージ](02-layers-and-packages.md#端末へ届ける口が2つある理由)で説明しました。ここでは、登録から終わりまでを追います。

```mermaid
sequenceDiagram
  participant H as httpapi
  participant S as Subscribe
  participant M as memdelivery
  participant L as Logout
  H->>S: Execute(資格、自分の口)
  Note over S: ログイン状態を確かめ<br>口を包む
  S->>M: Register(利用者、ログイン状態、包んだ口)
  M-->>S: 登録を解除する関数
  S-->>H: 期限、解除する関数
  Note over H: 接続を受け付けて待つ
  Note over L: 同じ端末でログアウト<br>ログイン状態を消す
  L->>M: Terminate(ログイン状態)
  M->>S: 包んだ口の Terminate
  S->>H: 自分の口の Terminate
  Note over H: 理由の符号を付けて<br>接続を閉じる
```

図では、登録の直後にログイン状態を確かめ直す手順を省きました([ユースケースの資料](05-usecase.md#18のユースケース))。

`memdelivery` は、利用者とログイン状態の識別子から口を引くだけです。相手が WebSocket であることも、なぜ終わらせるのかも知りません。どの口を終わらせるかは、`Logout` が決めます([ADR-0011](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0011-delivery-stop-on-login-invalidation.md)「理由」)。

どちらの口にも「呼び出した側を、待たせない」という約束があります。1人の通信が遅いだけで、ほかの人の送信が止まるのを防ぐためです。ハンドラーの口は、値を待ち行列に入れてすぐに戻ります。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 出力ポートにも、専用のデータ構造を置く | 同じ概念の写しをすべての境界に持ち、変換が要る | ADR-0001「検討した代替案」 |
| ユースケースが、トランザクションの開始と終了を出力ポートとして呼ぶ | 確定の範囲の制御がユースケースに現れる。その間に呼んでよい操作を検査できない | ADR-0001、ADR-0014「検討した代替案」 |
| 「引く」「保存する」だけの汎用の操作にする | 資格を1回だけ使えることなどを、保管先の制約だけでは表せない | ADR-0014「検討した代替案」 |
| 配信のアダプターが、接続を持って書き込む(口が1つで済む) | 届ける内容を、アダプターが決めることになる | [ADR-0005](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0005-delivery-destination-registry.md)「検討した代替案」 |

払うものもあります。汎用の操作を組み合わせられないので、`Accounts` には操作が19あります。約束のコメントも長くなります(ADR-0014「帰結」)。

## つまずきやすい点

- **操作の名前だけでは、触れる範囲が分からない。** `Accounts` の `ChangeSecret` は、ログイン状態も消します。ログイン状態の出力ポートは別(`Sessions`)なので、名前からは気付けません。約束のコメントを読みます。
- **`found` が `false` でも、エラーではない。** 「探したが、いなかった」は正常な結果です。`err` を先に見て、次に `found` を見ます。
- **`Allow` と `CountAttempt` の数は、混ざらない。** 同じ `Key` を渡しても、別に数えます。
- **`nil` の意味は、項目の型のコメントにある。** `SendMessageInput` の `nil` は「指定がない」です。`ListConversationsOutput` の `Next` の `nil` は「続きがない」です。
- **入力ポートの側の口は、外側が実装する。** ほかの入力ポートはユースケースが実装しますが、`DeliverySink` だけは逆です。

## 確認問題

**問1.** 調査をしやすくするため、`ReasonNotFound` とは別に `ReasonNotParticipant`(参加者でない)を加え、応答は同じ 404 にしようと考えました。何が問題ですか。

<details>
<summary>答え</summary>

応答が同じ間は、外からは区別できません。しかし、「区別してはいけない」という決まりが、ハンドラーの書き方に頼ることになります。誰かが応答を書き分けると、会話の存在が漏れます。

理由を1つにしておけば、ハンドラーは区別する材料を持ちません。型で守れることは、型で守ります。

</details>

**問2.** `memdelivery` が、ハンドラーの `inport.DeliverySink` をそのまま持てば、`MessageSink` は要らなくなりそうです。なぜできないのですか。

<details>
<summary>答え</summary>

`outport.Delivery` の `Register` に `inport.DeliverySink` を書くことになります。`outport` は `inport` を `import` できません。`memdelivery` も同じです。

仮に許しても、ログイン状態の期限を確かめてから届ける処理(AUTH-26)の置き場所がなくなります。今は、ユースケースが包んだ口の中にあります。

</details>

**問3.** 別の人が、`outport.MessageStore` の新しい実装を書きました。コンパイルは通ります。「同時に保管しても、順序が重複しない」ことは、どうすれば確かめられますか。

<details>
<summary>答え</summary>

その実装に対して、同時に `Save` を呼ぶテストを書きます。コンパイラーが確かめるのは、メソッドの形だけです。

ユースケースのテストでは見つかりません。そこでは `MessageStore` を偽の実装に替えているためです。

</details>

## 次に読む資料

[ユースケース](05-usecase.md)

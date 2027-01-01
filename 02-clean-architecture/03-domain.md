# ドメイン

## この資料で分かること

- `domain` パッケージに何を置き、何を置かないか
- 検証を通った値だけを、型で見分ける方法
- 保管した値を作り直す「再現」が、検証をやり直さない理由
- 2人の組、期限、案内の言語の規則を、どう型にしたか

先に読む資料: [層とパッケージ](02-layers-and-packages.md)

## ドメインに置くもの

ドメインは最も内側の層です。利用者、会話、メッセージと、それらが常に満たす規則を置きます([ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「決定」)。ほかの層は何も `import` しません。

使っている標準ライブラリは、文字、時刻、ハッシュの計算など、値を計算するためのものだけです。通信も、ファイルの読み書きも、データベースもありません。

型は、役割で5つに分けられます(分け方は解釈)。

| 役割 | 型 |
|---|---|
| 入力を検証して作る値 | `Body`、`Contact`、`Handle`、`DisplayName`、`Secret`、`ConversationID`、`SendID`、`Position`、`ListPosition`、`Token` |
| 外側が決め、中身を解釈しない値 | `UserID`、`SessionID`、`StoredSecret` |
| 計算で求める値 | `TokenHash` |
| 規則を持つ小さな型 | `Pair`(1on1会話の2人)、`Language`(案内の言語) |
| 上の値をまとめたもの | `User`、`Session`、`Conversation`、`Draft`、`Message`、`ListedConversation`、`Application`、`ResetApplication`、`ContactChange` |

`Token` は少し特別です。利用者から受け取った文字列を検証して作る場合(`ParseToken`)と、乱数から新しく作る場合(`NewToken`)があります。

### 置かないもの

規則に見えても、ドメインにないものがあります。

| 規則 | 置き場所 | 理由 |
|---|---|---|
| 識別名が、ほかの利用者に使われていない | 出力ポートの約束と、ユースケース | 保管したデータを見ないと分からない |
| ログインしているか、会話の参加者か | ユースケース | 操作ごとの手順である。ただし「2人のどちらかであるか」の計算はドメインにある |
| 1時間に20回まで、などの上限 | ユースケースの定数 | 操作ごとの上限である |
| 申し込みは24時間有効、などの長さ | ユースケースの定数 | 同上。「期限を過ぎたか」の比較はドメインにある |

ドメインの規則は、**渡された値だけで答えが出るもの**です(解釈)。

## 検証を通った値だけを、型にする

本文の検証 `NewBody` の前半は、[考え方の資料](01-concepts.md#関心の分離)で見ました。結果の型はこうなっています。

[domain/body.go の Body](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L19-L22)

```go
// Body は、検証を通った本文。受け取った通りに持つ(揃えない)。
type Body struct {
	text string
}
```

ただの文字列を、わざわざ構造体で包んでいます。大事なのは `text` が小文字で始まることです。Go では、小文字で始まる項目は、ほかのパッケージから読み書きできません。そのため、`domain` の外で中身のある `Body` を作る方法は、2つの関数だけになります。

- `NewBody`: 検証して作る
- `RestoreBody`: 保管した値から作り直す(次の節)

受け取る側は、引数の型を見れば検証済みだと分かります。たとえば `outport.MessageStore` の `Save` は、`domain.Body` を持つ `domain.Draft` を受け取ります。検証を忘れて `string` を渡すと、コンパイルが失敗します。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
func save(body string)      // 検証済みかどうかは、呼ぶ側を調べないと分からない
func save(body domain.Body) // 検証を通った値しか渡せない
```

### どんな規則があるか

規則の定めは[仕様](../../../../ca-chat-app/blob/v0.1.0/docs/spec.md)にあります。長さは、`Contact` を除き、Unicode のスカラー値の数で数えます。

| 型 | 主な規則 | 項目 |
|---|---|---|
| `Body` | 2,000文字まで。改行とタブ以外の制御文字は使えない。空白だけは不可 | MSG-01〜04 |
| `Handle` | 3〜20文字。英小文字、数字、`_` だけ | AUTH-05 |
| `DisplayName` | 1〜50文字。制御文字は使えない(改行も)。空白だけは不可 | AUTH-06 |
| `Contact` | 254文字まで。`@` が1つ。前後の部分にも、長さと文字の規則がある | AUTH-04 |
| `Secret` | 15〜128文字。文字の種類は問わない | AUTH-07 |
| `ConversationID`、`SendID` | UUID の形。英字は小文字だけ | CNV-06、MSG-10 |
| `Position` | 数字だけ。1以上 | MSG-17 |
| `ListPosition` | `<日時のマイクロ秒>_<会話の識別子>` の形 | CNV-11 |

**判定の順も、規則の一部です。** 2,001文字で、制御文字も含む本文は、「長すぎる」と「使えない文字がある」の両方に当たります。どちらを返すかは仕様の表の順で決まります。`NewBody` は、その順に判定して、最初に当たった理由を返します。

**大文字を小文字に揃えるのは、連絡先(メールアドレス)だけです。** `Alice@Example.com` と `alice@example.com` を同じ連絡先として扱うためです。ほかの値は、受け取ったまま持ちます。識別子と資格は、大文字を小文字に直さずに拒否します。表記の違いで、同じものが別のものに見えるのを防ぐためです。

### エラーは、種類だけを伝える

検証のエラーは、あらかじめ作った値です。

[domain/body.go のエラー](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L9-L14)

```go
// 本文の検証の、拒否の理由(MSG-01〜04)。文面に、本文を含めない(CMN-04)。
var (
	ErrBodyInvalidChar = errors.New("domain: 本文が、使えない文字を含む")
	ErrBodyTooLong     = errors.New("domain: 本文が、長さの上限を超える")
	ErrBodyEmpty       = errors.New("domain: 本文が、空である")
)
```

「`…` は使えません」のように入力の値を入れたくなりますが、入れていません。エラーの文面はログに出ることがあり、CMN-04 が、本文や連絡先などをログに含めることを禁じているためです。

このエラーは、利用者への応答にはなりません。ユースケースが、入力ポートの「拒否の理由」に置き換えます。[次の資料](04-ports.md#拒否と失敗を分ける)で扱います。

## 再現: 保管した値を、検証せずに戻す

データベースから読んだ本文は、ただの文字列です。`Body` に戻すには、もう1つの関数を使います。

[domain/body.go の RestoreBody](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L53-L56)

```go
// RestoreBody は、保管した値から、本文を再現する。検証を、やり直さない。
//
// 保管からの再現に限って使う。規則を改めた後も、保管済みのメッセージを、読めるようにするためである。
func RestoreBody(stored string) Body { return Body{text: stored} }
```

`NewBody` を使い回さない理由は、コメントにあります。上限を2,000文字から1,000文字に変えたとします。`NewBody` で読み戻すと、以前は正しかった1,500文字のメッセージがエラーになり、履歴を読めなくなります。

```mermaid
flowchart LR
  REQ["要求の文字列"] -->|"NewBody<br>検証する"| B["Body"]
  B -->|"String"| DB[("保管先")]
  DB -->|"RestoreBody<br>検証しない"| B2["Body"]
```

規則は**入ってくる時に1度だけ**当てる、という考え方です(解釈)。

再現のための関数があるのは、`Body`、`Contact`、`Handle`、`DisplayName`、`ConversationID`、`SessionID`、`StoredSecret`、`Pair` の8つです。ないものにも理由があります。

- `Secret` と `Token` は、そのままの値を保管しません。戻す場面がありません。
- `SendID` は、保管しますが、読み出して使う場面がありません。
- `UserID` と `Position` は、文字列と整数に名前を付けただけの型です。型の変換で作れます。

再現の関数を使うのは、出力側のアダプターです。ほとんどは `pgstore` で、`secrethash` も、計算した値を `StoredSecret` に包むために使います。

## 2人の組

1on1会話は、2人の利用者で決まります。アリスからボブへ送っても、ボブからアリスへ送っても、同じ会話です。この規則を `Pair` が担います。

[domain/pair.go の Pair と NewPair](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/pair.go#L8-L24)

```go
// Pair は、1on1会話の2人。順序を持たない。
//
// 同じ2人からは、どちらを先に渡しても、同じ値になる。値を比べられる(==)。
type Pair struct {
	low, high UserID
}

// NewPair は、2人を、決まった順に並べ直して保持する。
func NewPair(a, b UserID) (Pair, error) {
	if a == b {
		return Pair{}, ErrSelfPair
	}
	if a > b {
		a, b = b, a
	}
	return Pair{low: a, high: b}, nil
}
```

並べ直してから持つので、どちらを先に渡しても同じ値になります。Go の構造体は、すべての項目が比べられる型なら `==` で比べられます([Go の言語仕様「Comparison operators」](https://go.dev/ref/spec#Comparison_operators)。2027-01-01 に確認)。

この型は、3つの規則を1か所に集めています。

- 自分自身は、会話の相手にできない(`NewPair` がエラーを返す)
- 同じ2人の会話は、渡す順によらず同じ組で表せる
- ある利用者が、2人のどちらかであるか(`Includes`)

`Includes` は、他人の会話を読ませないための判定で使います。ドメインは「2人に含まれるか」を答えるだけです。含まれない場合にどう応答し、何を記録するかは、ユースケースが決めます。

「同じ2人の会話は1つだけ」という規則は、`Pair` だけでは守れません。2人が同時に最初のメッセージを送ると、会話が2つできる恐れがあります。こちらは[出力ポートの約束](04-ports.md#操作の約束)になっています。

## 期限

ログイン状態と、3種類の申し込み(登録、再設定、連絡先の変更)には期限があります。

[domain/session.go の Session](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/session.go#L18-L26)

```go
// Session は、ログイン状態(AUTH-23)。
type Session struct {
	ID        SessionID
	User      UserID
	ExpiresAt time.Time
}

// ExpiredAt は、now の時点で、有効期限を過ぎているかを返す(AUTH-24)。期限ちょうどは、過ぎたものとする。
func (s Session) ExpiredAt(now time.Time) bool { return !now.Before(s.ExpiresAt) }
```

AUTH-24 は、ログイン状態が30日で無効になるという項目です。見てほしい点が2つあります。

**「ちょうど」の扱いを、1か所で決めている。** `now` が `ExpiresAt` と等しければ、期限を過ぎたものとします。使う側がそれぞれ比較を書くと、`>` と `>=` が混ざります。4つの型が同じ形の `ExpiredAt` を持ち、[1つのテスト](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/expiry_test.go)がまとめて確かめています。

**時刻を、引数で受け取る。** `ExpiredAt` の中で `time.Now()` を呼んでいません。そのため、30日待たなくても、期限の直前と直後を確かめられます。時刻を誰が取るかは、[ユースケースの資料](05-usecase.md#時計と乱数は外から受け取る)で説明します。

## 案内の言語

システムが送るメール(案内)は、利用者が選んだ表示言語で書きます。端末は、要求に `"ja"` や `"en"` を添えます。

[domain/language.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/language.go#L3-L25)

```go
// Language は、対応する言語(日本語、英語)の、どちらかを表す。ゼロ値は、英語である。値を比べられる(==)。
//
// 取りうる値を、この2つに限るため、項目を公開しない。値は、English と Japanese で得る。
type Language struct {
	japanese bool
}

// English は、英語を返す。
func English() Language { return Language{} }

// Japanese は、日本語を返す。
func Japanese() Language { return Language{japanese: true} }

// NoticeLanguage は、要求に添えられた値から、案内の言語を決める(LNG-07)。
//
// raw が、"ja" に一致すれば、日本語を、そのほか(nil、"en"、対応する言語を示さない値)であれば、英語を返す。
// 大文字と小文字を区別し、地域を示す部分("ja-JP")と、前後の空白を、許さない。
func NoticeLanguage(raw *string) Language {
	if raw != nil && *raw == "ja" {
		return Japanese()
	}
	return English()
}
```

`NoticeLanguage` はエラーを返しません。LNG-07 が、知らない言語を添えた要求も拒否せず、英語で送ると定めているためです。

`Language` の形は、Go でよく見る書き方と違います。ふつうは、整数の型に定数を並べます。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
type Language int

const (
	English Language = iota
	Japanese
)
```

この形だと、ほかのパッケージが `Language(99)` と書いて、3つ目の値を作れます。受け取ったアダプターは、知らない値をどの言語で送るかを判断しなければなりません。しかし、それは LNG-07 の判定で、アダプターには置けません。公開しない真偽値にすれば、取りうる値は2つだけです。この経緯は[観察記録](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md)の O-18 に残っています。

## 値を見せない型

パスワードを表す `Secret` と、資格を表す `Token` は、うっかりログに出ないように作られています。

[domain/secret.go の Reveal と Format](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/secret.go#L42-L46)

```go
// Reveal は、受け取った通りの値を返す。保管する値の計算と、保管した値との照合にだけ使う。
func (s Secret) Reveal() string { return s.value }

// Format は、どの書式の指定でも、値を出さない。
func (s Secret) Format(f fmt.State, _ rune) { redact(f) }
```

ほかの型は `String()` で文字列を返します。この2つは `Reveal()` という目立つ名前にしてあり、`fmt.Printf` などに渡しても「(伏せた値)」としか出ません。

ただし、抜け道があります。`Secret` を、別の構造体の小文字で始まる項目に入れ、その構造体を `fmt` に渡すと、値が出ます。`fmt` は、公開しない項目の書式のメソッドを呼べないためです([fmt「Printing」](https://pkg.go.dev/fmt#hdr-Printing)。2027-01-01 に確認)。`Secret` のコメントは、そのような項目に入れないよう求めています。

## なぜこうしたか

規則をドメインに集めると、HTTP もデータベースも使わずに確かめられます。[domain のテスト](../../../../ca-chat-app/tree/v0.1.0/server/internal/domain)は、値を渡して結果を見るだけです。

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| ハンドラーからも、ドメインの規則を呼べるようにする | ユースケースを通らずに判定する近道を、検査で止められない | ADR-0001「検討した代替案」 |
| 案内のアダプターが、言語の文字列をそのまま受け取って選ぶ | 入力の値が出力ポートを越え、アダプターが判定することになる | [ADR-0013](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0013-notice-delivery.md)「検討した代替案」 |
| 言語を、整数の型と定数で表す | 定めのない値を作れる | 観察記録 O-18 |
| 資格を作る乱数を、ドメインが標準ライブラリから直接読む | 時計を関数で受け取る前例に合わせ、生成の時に受け取る形にした | 観察記録 O-12 |

## つまずきやすい点

- **ゼロ値は、検証を通っていない。** Go では、`var body domain.Body` と書くだけで、空の `Body` ができます([Go の言語仕様「The zero value」](https://go.dev/ref/spec#The_zero_value)。2027-01-01 に確認)。公開しない項目でも、これは防げません。`SendMessage` は、本文がない要求でゼロ値のまま進みますが、保管の前に「送信の形の誤り」として拒否します。
- **形が正しいことと、使ってよいことは違う。** `ParseConversationID` が通っても、その会話が存在するとは限りません。参加者であることも分かりません。
- **再現と検証の取り違えは、`import` の検査では見つからない。** 出力側のアダプターは `domain` を `import` できるので、`NewBody` も呼べます。使うのは再現の関数だけ、という決まりは、レビューで確かめます(ADR-0001「帰結」)。
- **`len` は文字数ではない。** Go の `len` は、文字列のバイト数を返します。`Body` などは `utf8.RuneCountInString` を使います。`Contact` が `len` で済むのは、使える文字を ASCII に限っているためです。

## 確認問題

**問1.** 表示名の上限を、50文字から30文字に変えました。40文字の表示名を登録済みの利用者は、どうなりますか。

<details>
<summary>答え</summary>

これまでどおり表示されます。保管した表示名は `RestoreDisplayName` で作り直し、検証をやり直さないためです。

識別名だけを変える編集もできます。プロフィールの編集は、要求が伴う項目だけを検証するためです(AUTH-43)。表示名を変えるときは、新しい値に30文字の上限が当たります。

</details>

**問2.** `ExpiredAt` を、引数なしで中で `time.Now()` を呼ぶ形に変えました。何が困りますか。

<details>
<summary>答え</summary>

テストで時間を進められなくなります。「期限ちょうど」の確認は、実質的に書けません。

また、1つの操作の中で `ExpiredAt` を2回呼ぶと、時刻が違うので、答えが変わることがあります。ca-chat-app は、操作の最初に時刻を1度だけ取り、同じ値を使い回します。

</details>

**問3.** 「識別名が、ほかの利用者に使われていない」ことを、`NewHandle` で確かめられますか。

<details>
<summary>答え</summary>

確かめられません。保管したデータを見る必要がありますが、ドメインは保管先を知りません。

出力ポートを引数で渡す形も書けません。`domain` は `outport` を `import` しない決まりです。`outport` が `domain` を `import` しているので、書けば循環になり、コンパイルも失敗します。

ca-chat-app では、ユースケースが出力ポートに尋ね、最後は保管先の「重複を許さない制約」で確かめます。

</details>

## 次に読む資料

[入力ポートと出力ポート](04-ports.md)

# 変更の練習

## この資料で分かること

- 変更の内容から、触る層を予想する方法
- 予想と実際が、どこで食い違いやすいか
- 検査とテストが、変更のどの誤りを止め、どれを止めないか

先に読む資料: [得たものと、払ったもの](13-tradeoffs.md)

## 進め方

どの練習も、**先に予想してから、確かめます**。予想を紙に書いてから、答えを開いてください。外れたところに、学ぶことがあります。

予想するときは、変更を次の問いに当てます。

```mermaid
flowchart TD
  Q1{"渡された値だけで<br>決まる規則か"} -->|はい| D["ドメイン"]
  Q1 -->|いいえ| Q2{"手順や判定の順、<br>回数の上限か"}
  Q2 -->|はい| U["ユースケース"]
  Q2 -->|いいえ| Q3{"外とのやり取りの<br>しかたか"}
  Q3 -->|受ける側| I["入力側の<br>アダプター"]
  Q3 -->|頼む側| O["出力側の<br>アダプター"]
  U -.->|境目を越える値が<br>増えるなら| P["ポートも"]
```

| 練習 | 手を動かすか | 目安 |
|---|---|---|
| 1. 実際にあった変更を予想する | 読むだけ | 易しい |
| 2. 表示名の上限を変える | 1行 | 易しい |
| 3. ログイン状態の期限を、画面に渡す | 4ファイルとテスト | ふつう |
| 4. 計数の部品を差し替える | 新しいパッケージ | ふつう |
| 5. 飛ばしを書いてみる | 2回書く | ふつう |
| 6. 誤りを見つけるテストを当てる | 1行ずつ | やや難しい |

### 準備

ca-chat-app を手元に取得し、README「[端末を用意する](../../../../ca-chat-app/blob/v0.1.0/README.md)」を済ませます。練習用のブランチを `v0.1.0` から作ると、いつでも元に戻せます。

```text
git switch -c practice v0.1.0
```

使うコマンドは4つです。

| すること | コマンド |
|---|---|
| 速いテストだけ | `docker compose --profile check run --rm --no-deps go go test ./internal/domain/ ./internal/usecase/` |
| サーバーのテストをすべて | `make server-test` |
| 構造の検査だけ | `docker compose --profile check run --rm go-arch-lint check --project-path /app` |
| サーバーの検査をすべて | `make server-lint` |

1つの練習が終わったら、`git stash -u` などで変更を片付けてから、次へ進みます。

答えは、`v0.1.0` の写しに実際に変更を加え、テストと検査を動かして確かめました(2027-01-02)。

ここでの練習は、コードだけを変えます。ca-chat-app の実際の開発では、先に仕様を変え、開発者のレビューを受けます。

## 練習1. 実際にあった変更を予想する

最初のメッセージは、相手を識別名で指定して送ります。ところが、相手が識別名を変え、別の人が同じ識別名を使い始めると、別の人に届く恐れがありました。

そこで、識別名に加えて「相手を識別する値」も要求に添え、**両方が同じ利用者を指すときだけ送る**ように変えました(MSG-06)。

**予想すること。** サーバーの、テストを除くファイルは、いくつ変わりましたか。どの層ですか。変わらなかった層はどれですか。

<details>
<summary>答え</summary>

5つです([観察記録](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-26) O-26)。

| 層 | ファイル | 変えたこと |
|---|---|---|
| 入力側 | `httpapi/request.go` | 要求の本体の型に、項目を加えた |
| 入力側 | `httpapi/operations.go` | 入力のデータ構造に詰めた |
| 入力ポート | `inport/inport.go` | 入力のデータ構造に、項目を加えた |
| ユースケース | `usecase/send_message.go` | 有無の判定を加え、共通の関数を呼んだ |
| ユースケース | `usecase/common.go` | 2つが一致するかを確かめる関数を加えた |

出力ポート、`pgstore`、ドメインは変わっていません。利用者を識別名で引く操作は、もともとありました。引いた利用者の識別子と比べるのは、ユースケースだけで済みます。

**外れやすいところ。** 「相手を確かめるのだから、SQL も変わる」と予想しがちです。新しい値が要求に増えても、**保管先に新しいことを尋ねない**なら、出力側は動きません。

今のコードは [findSpecifiedPartner](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/common.go#L82-L91) で読めます。

</details>

## 練習2. 表示名の上限を変える

表示名の長さの上限を、50文字から30文字に変えます(AUTH-06)。

**予想すること。**

1. 変えるファイルは、どれですか。
2. 変えた後、落ちるテストはどのパッケージですか。`usecase`、`httpapi`、`apptest` は落ちますか。
3. Go のコードのほかに、直すものはありますか。

<details>
<summary>答え</summary>

**1.** [domain/display_name.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/display_name.go#L16-L17) の定数だけです。

**2.** 落ちるのは `domain` の `TestNewDisplayName` だけでした。「50文字は受け付ける」という境目の確認が、2つ落ちます。

```text
--- FAIL: TestNewDisplayName/長さ_50
    エラーが、期待と違う: got domain: 表示名が、長すぎる, want <nil>
```

ほかの層のテストは、上限がいくつかを知りません。「長すぎる表示名は断る」という手順は、変わっていないからです。

**3.** あります。

- 仕様の AUTH-06 と、ドメインのテストの境目の値
- クライアントの説明文。[日本語](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/texts/texts-ja.ts#L44)と[英語](../../../../ca-chat-app/blob/v0.1.0/client/src/ui/texts/texts-en.ts#L46)に「50文字まで」と書いてあります

**外れやすいところ。** 最後の説明文です。**サーバーのテストはすべて直したのに、画面だけが古い上限を案内する**ことになります。層の検査も、型の検査も、この食い違いを見つけません。言葉で書いた規則の写しは、層の外に残ります。

すでに40文字の表示名を使っている人がどうなるかは、[ドメインの資料](03-domain.md#確認問題)の問1で扱いました。

</details>

## 練習3. ログイン状態の期限を、画面に渡す

ログインしているかを確かめる要求(`GET /api/session`)の応答に、ログイン状態の期限を添えます。画面に「あと3日でログインが切れます」と出すためです。

<!-- 引用ではない -->
```json
{"id": "…", "handle": "alice", "displayName": "アリス", "expiresAt": "2027-01-31T12:00:00.000Z"}
```

**予想すること。**

1. 変える層はどれですか。`pgstore` の SQL や、出力ポートは変わりますか。
2. 入力ポートの結果の型 [ProfileOutput](../../../../ca-chat-app/blob/v0.1.0/server/internal/inport/inport.go#L154-L159) に `ExpiresAt` を足すのが、最も短い変更です。何が問題ですか。

<details>
<summary>答え</summary>

**1.** 入力ポート、ユースケース、入力側のアダプターの3つです。テストを除くファイルは4つでした。

| ファイル | 変えたこと |
|---|---|
| `inport/inport.go` | 結果の型 `CurrentUserOutput` を加え、`CurrentUser` の戻り値を変えた |
| `usecase/current_user.go` | 期限を詰めた |
| `httpapi/response.go` | 応答の形 `currentUserJSON` を加えた |
| `httpapi/session.go` | 新しい形で応答した |

出力ポートと `pgstore` は変わりません。期限は、`authenticate` がログイン状態を確かめるときに、すでに読んでいるからです。**必要な値が、もう内側に来ていることがあります。**

ユースケースの変更は、最後の1行です。

<!-- 引用ではない -->
```go
return inport.CurrentUserOutput{User: toProfile(user), ExpiresAt: session.ExpiresAt}, nil
```

応答の形は、プロフィールの形を埋め込むと、項目が同じ段に並びます。

<!-- 引用ではない -->
```go
type currentUserJSON struct {
	profileJSON
	ExpiresAt string `json:"expiresAt"`
}
```

**2.** `ProfileOutput` は、5つの操作の結果で使われています。そのうち2つは、**会話の相手のプロフィール**です。項目を足すと、相手の応答にも `expiresAt` という項目が現れます。詰め忘れればゼロ値の日時が、詰め方を間違えれば自分の期限が、相手の情報として届きます。

似た形でも、意味の違う結果には別の型を使います。`LoginOutput` も、プロフィールと期限を別の項目で持っています。

**テスト。** 直したのは7ファイルでした。`usecase` と `httpapi` は、戻り値の型が変わったので、コンパイルが失敗して教えてくれます。`apptest` は、応答の全文を比べているテストが13落ちました。

**画面。** クライアントの [parseProfile](../../../../ca-chat-app/blob/v0.1.0/client/src/api/transport.ts#L59-L64) は、知らない項目を読み飛ばす書き方です。サーバーだけを先に変えても、画面は壊れないはずです(コードを読んで確かめただけで、動かしてはいません)。期限を表示するには、ここで読むように変えます。

</details>

## 練習4. 計数の部品を差し替える

頻度の上限は「直前の1時間」で数えています。運用する人から「毎時0分に回数が戻るほうが、利用者に説明しやすい」と言われたとします。数え方の違う部品を新しく作り、差し替えてみます。

1. `internal/adapter/memlimit` をディレクトリごと写し、`internal/adapter/fixedlimit` を作る。テストのファイルも写し、パッケージの名前を変える。
2. `dropOldRequests` の中で、古い記録を除く条件を、次のように変える。

<!-- 引用ではない -->
```go
r.times = slices.DeleteFunc(r.times, func(at time.Time) bool { return at.Before(now.Truncate(window)) })
```

3. `app.New` で、`memlimit.New()` の代わりに `fixedlimit.New()` を使う。

`now.Truncate(window)` は、時刻を期間の区切りまで切り捨てます。期間が1時間なら、毎時0分です。

**予想すること。**

1. この3つだけで、`make server-lint` は通りますか。
2. ユースケースは変わりますか。`usecase` と `apptest` のテストは通りますか。
3. `fixedlimit` に写したテストは通りますか。

<details>
<summary>答え</summary>

**1.** 通りません。構造の検査が3件を挙げました。新しいパッケージと、そのテストのファイルが、どの部品にも割り当てられていません。`app` が `fixedlimit` を `import` することも、許されていません。

`server/.go-arch-lint.yml` の3か所を直すと通ります。`components` に `fixedlimit` を加え、`deps` に `{ mayDependOn: [outport, domain] }` を加え、`app` の許可に加えます。

**2.** ユースケースは1行も変わりません。`usecase` のテストも `apptest` も、すべて通りました。

**3.** 落ちます。`TestAllow` と `TestPurge` です。

```text
--- FAIL: TestAllow
    2回目が、期間の中にある間: got true, want false
```

ここが、この練習の要点です。差し替えは、コンパイルも、検査も、ユースケースのテストも、全体のテストも通りました。しかし、**出力ポートの約束を破っています**。

[outport/outport.go の Allow の約束](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go#L312-L315)

```go
	// Allow は、すべての単位について、直前の Window のうちに数えた数が、Max より少なければ、すべてに、1回数えて、
	// true を返す。どれかが、達していれば、どれにも数えずに、false を返す(CMN-11)。
	// 数えた時点から、Window ちょうどが過ぎたものは、数に入れない。
	Allow(now time.Time, limits ...Limit) (allowed bool)
```

新しい部品は「直前の Window のうちに」を守っていません。12時59分に20回、13時0分にもう20回を通してしまいます。1分ほどの間に、上限の2倍です。

約束を変えればよい、とも言い切れません。仕様の CMN-11 も「直前の、その期間のうちに数えた要求」と定めているので、先に仕様を変えることになります。

**アダプターを差し替えるときに写すべきものは、コードよりも、約束とそのテスト**です。写したテストがなければ、この違反には誰も気付きませんでした。

</details>

## 練習5. 飛ばしを書いてみる

飛ばしは、読むだけでなく、1度自分で書いてみると見分けられるようになります。期限を過ぎたログイン状態を今すぐ消す経路 `POST /api/cleanup` を、ユースケースを通らずに作ってみます。

**1回目。** `httpapi` の `Config` に `Sessions outport.Sessions` という項目を足し、ハンドラーから `DeleteExpiredSessions` を呼びます。`app.New` で `cfg.Sessions` を渡します。

**2回目。** 検査に止められたら、`outport` を `import` せずに、同じことを実現してください。

**予想すること。** 2回目は、何が止めますか。

<details>
<summary>答え</summary>

1回目は、go-arch-lint が止めます。`httpapi` は `outport` に依存できません。

2回目は、`httpapi` の中に、同じ形のメソッドを持つインターフェイスを定義すると書けます。**何も止めません。** コンパイル、go-arch-lint、golangci-lint、サーバーのすべてのテストが通りました。書き方は[構造を検査で守る](11-enforcing-structure.md#検査が止めない抜け道)にあります。

止めるのは、レビューだけです。では、レビューで何と指摘しますか。例を挙げます(解釈)。

- どの時刻を基準に消すかを、ハンドラーが決めている。`time.Now()` を直接呼ぶので、テストで時間を進められない
- 消せなかったときの記録が、ほかの消す処理と違う形になる
- 「期限を過ぎたものは、いつ消えるか」を `PurgeExpired` で調べた人が、この経路を見落とす
- 誰でも呼べる。ログインの確認は、ユースケースにある

正しくは、`inport` に操作を加えるか、既にある `PurgeExpired` を使います。なお、この経路自体は ca-chat-app の機能にありません。練習のためのものです。

</details>

## 練習6. 誤りを見つけるテストを当てる

次の誤りを、1つずつ入れます。サーバーのテストをすべて動かしたとき、どのパッケージが落ちるかを予想してください。選ぶのは、`domain`、`usecase`、`httpapi`、`pgstore`、`apptest` です。複数のこともあります。

| # | 入れる誤り | 場所 |
|---|---|---|
| A | 本文の上限の比較を、`>` から `>=` に変える | [domain/body.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body.go#L33) |
| B | `if created` を外し、送り直しでも配信する | [usecase/send_message.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message.go#L87) |
| C | 会話の行を引く SQL から、`FOR UPDATE` を除く | [pgstore/pgstore.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L75) |
| D | `NewLogout` にだけ、別に作った `memdelivery` を(`outport.Delivery` の変数で受けて)渡す | [app/app.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L72) |
| E | `httpapi.Config` の `Login:` の行を消す | [app/app.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/app/app.go#L71) |

<details>
<summary>答え</summary>

| # | 落ちたパッケージ | 落ちたテスト |
|---|---|---|
| A | `domain`、`apptest` | `TestNewBody`、`TestBodyValidation` |
| B | `usecase`、`apptest` | `TestSendMessageDuplicate`、`TestSameSend`、`TestConcurrentSameSend` |
| C | `pgstore` だけ | `TestSaveConcurrentPositions` |
| D | `apptest` だけ | `TestLogout` |
| E | `apptest` だけ | 48のうち40 |

**A。** ちょうど2,000文字の本文が断られます。`usecase` のテストは、境目の長さまでは試していないので落ちません。境目を見るのはドメインの役目、という割り振りが表れています。

**B。** 2つの層で落ちます。手順の誤りなので `usecase` が、利用者に2回届くので `apptest` が見つけます。

**C。** 同じ会話に20通を同時に保管するテストだけが見つけました。4回動かして、4回とも同じ結果でした。`apptest` にも「2人が同時に最初のメッセージを送る」テストがありますが、通ってしまいます。同時の数が少ないと、この誤りは表に出ないことがあります(解釈)。**ふだん使っていても気付きにくく、混んだときにだけ現れる**種類の誤りです。

**D。** コンパイルも検査も通ります。ログアウトは成功し、Cookie も消えます。ただ、配信の接続だけが閉じません。部品はどれも正しく、つなぎ方だけが誤っているので、見つけられるのは `apptest` だけです。落ちたテストは1つでした。この1つがなければ、気付けません。

**E。** これもコンパイルを通ります。省いた項目は `nil` になり、最初のログインで異常(パニック)が起きます。利用者を用意する段階で失敗するので、ほとんどのテストが落ちます。

D と E が、`apptest` が `app.New` を使う理由です。

</details>

## つまずきやすい点

- **「直すファイルの数」だけで、良し悪しを決めない。** 練習3は4つのファイルを直しますが、どれも数行で、どこを直すかは型が教えてくれます。
- **テストが通ったら終わり、ではない。** 練習2の画面の文言、練習5の飛ばしは、すべてのテストが通ります。
- **予想が外れたら、層の役割に戻る。** 「なぜこの層ではないのか」を、[7つの層](02-layers-and-packages.md#7つの層)の表で確かめると、次は当たりやすくなります。

## もう少し練習したい人へ

答えは用意していません。予想を書いてから、コードを読んで確かめてください。

- 送信にも、頻度の上限を加える。[FindConversation](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/find_conversation.go) が手本になる。`ReasonRateLimited` はすでにある
- ログインの成功を、本人にメールで知らせる。応答の前に送るか、切り離すかも決める
- 会話の一覧に、最後のメッセージの本文を添える。値はどこから来るか

## 次に読む資料

Clean Architecture の資料は、ここまでです。次は、興味のある分野へ進んでください。Go の書き方で引っかかった人は [このコードを読むための Go](../03-server/01-go-language.md)から、安全性が気になる人は [パスワードの保管](../04-security/01-password-storage.md)から始められます。

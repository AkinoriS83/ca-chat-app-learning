# 層ごとのテスト

## この資料で分かること

- 層ごとに、何を本物のまま使い、何を偽の実装に替えるか
- 偽の実装で確かめられることと、確かめられないこと
- 全層を通すテスト(`apptest`)が、何のためにあるか
- わざと誤りを入れたとき、どのテストが見つけたか

先に読む資料: [構造を検査で守る](11-enforcing-structure.md)

## 層を分けると、テストの境目ができる

層の境目にはインターフェイスがあります。インターフェイスの向こう側は、テストのときに別の実装へ替えられます。替えたものを、ここでは**偽の実装**と呼びます(英語では fake や stub と呼ばれます)。

ca-chat-app のサーバーは、層ごとに次のように確かめます([ADR-0006](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0006-check-and-test-tools.md)「決定」)。

| 対象 | 偽の実装に替えるもの | 本物を使うもの | 主に確かめること |
|---|---|---|---|
| ドメイン | なし | — | 規則の境界の値 |
| ユースケース | すべての出力ポート、時計、乱数 | ドメイン | 手順、判定の順、失敗したときの動き |
| 入力側のアダプター | 入力ポート | HTTP、WebSocket | 読み取り、詰め替え、応答の形 |
| `pgstore` | なし | PostgreSQL | 出力ポートの約束 |
| ほかの出力側のアダプター | 口、メールの受け口など、相手がある場合だけ | アダプター自身 | 出力ポートの約束 |
| 組み立て(`apptest`) | メールの送信だけ | ほかのすべて | つなぎ方、層をまたぐ振る舞い |

```mermaid
flowchart LR
  subgraph A["httpapi のテスト"]
    H["ハンドラー"] --> FI["偽の<br>入力ポート"]
  end
  subgraph B["usecase のテスト"]
    U["ユースケース"] --> FO["偽の<br>出力ポート"]
  end
  subgraph C["pgstore のテスト"]
    P["保管の<br>アダプター"] --> DB[("本物の<br>PostgreSQL")]
  end
```

`inport`、`outport`、`app` には、テストのファイルがありません。前の2つはインターフェイスとデータ構造だけで、確かめる動きがないためです。`app` は `apptest` が確かめます。

## ドメイン: 値を渡して、結果を見る

[domain/body_test.go の一部](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/body_test.go#L12-L60)

```go
	tests := []struct {
		name string
		raw  string
		want error // nil は、受け付けることを表す
	}{
		// …(略)
		// MSG-02
		{"MSG-02 2,000 は受け付ける", strings.Repeat("a", 2000), nil},
		{"MSG-02 2,001 は拒否する", strings.Repeat("a", 2001), ErrBodyTooLong},
		{"MSG-02 基本多言語面の外の文字 2,000 個は受け付ける", strings.Repeat(emoji, 2000), nil},
		{"MSG-02 基本多言語面の外の文字 2,001 個は拒否する", strings.Repeat(emoji, 2001), ErrBodyTooLong},
		// …(略)
	}
	for _, tt := range tests {
		t.Run(tt.name, func(t *testing.T) {
			body, err := NewBody(tt.raw)
			if !errors.Is(err, tt.want) {
				t.Fatalf("エラーが、期待と違う: got %v, want %v", err, tt.want)
			}
			if tt.want == nil && body.String() != tt.raw {
				t.Fatalf("本文を、受け取った通りに持っていない")
			}
		})
	}
```

準備するものがありません。2,000文字は通り、2,001文字は断る、という**境目の両側**を並べています。文字列の前にある `MSG-02` は仕様の項目のIDで、落ちたときに、どの決まりが破れたかがすぐ分かります。

このように、入力と期待する結果を表に並べて繰り返す書き方は、Go でよく使われます([Go Wiki「TableDrivenTests」](https://go.dev/wiki/TableDrivenTests)。2027-01-02 に確認)。

## ユースケース: 手順を確かめる

ユースケースのテストは、8つの出力ポートをすべて偽の実装に替えます。偽の実装は、ふつうの構造体です。

[usecase/fakes_test.go の Save](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/fakes_test.go#L100-L116)

```go
func (f *fakeStore) Save(_ context.Context, pair domain.Pair, draft domain.Draft) (domain.Message, bool, error) {
	noteEvent(f.events, "Save")
	f.savedPair, f.savedDraft = pair, draft
	if f.saveErr != nil {
		return domain.Message{}, false, f.saveErr
	}
	if f.saveResult != nil {
		return *f.saveResult, f.saveCreated, nil
	}
	return domain.Message{
		Conversation: domain.RestoreConversationID(convAliceBob),
		Position:     1,
		Sender:       draft.Sender,
		Body:         draft.Body,
		SentAt:       draft.SentAt,
	}, f.saveCreated, nil
}
```

渡された引数を覚え、あらかじめ決めた結果を返します。最初の行の `noteEvent` は、呼ばれた操作の名前を順に記録します。

[usecase/send_message_test.go の最初のテスト](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/send_message_test.go#L18-L35)

```go
// MSG-05、MSG-06: 相手を指定する形。保管の後に、会話の2人へ届ける(MSG-13)。
func TestSendMessageToPartner(t *testing.T) {
	f := newFixture(t)
	out, err := f.sendMessage().Execute(context.Background(), inport.SendMessageInput{
		Caller: as(alice), Partner: ptr("bob"), PartnerID: ptr(string(bob)), SendID: ptr(sendID1), Body: ptr("  こんにちは\n"),
	})
	if err != nil {
		t.Fatal(err)
	}
	wantEvents(t, f.events, "FindSession", "FindByHandle", "Save", "Deliver")
	if f.store.savedPair != mustPair(t, alice, bob) {
		t.Fatalf("保管の、2人の組が違う")
	}
	draft := f.store.savedDraft
	if draft.Sender != alice || draft.SendID.String() != sendID1 || draft.Body.String() != "  こんにちは\n" {
		t.Fatalf("保管する内容が違う: %+v", draft)
	}
	wantRecipients(t, f.delivery.deliveredTo, alice, bob)
```

`wantEvents` の1行が、このテストの中心です。ログイン状態を引き、相手を引き、保管し、**最後に**配信する、という順を確かめています。保管より先に配信するように書き換えると、ここで落ちます。

### 起こしにくい出来事を、起こす

偽の実装の強みは、本物ではめったに起きないことを、確実に起こせることです。

[usecase/change_secret_test.go のやり直しのテスト](../../../../ca-chat-app/blob/v0.1.0/server/internal/usecase/change_secret_test.go#L197-L208)

```go
// AUTH-40: 判定に使った秘密が、変わっていた場合は、ログイン状態の判定から、やり直す。試行を数え直さず、計算も、やり直さない。
func TestChangeSecretRetries(t *testing.T) {
	f := newFixture(t)
	f.accounts.stale = 2
	if err := f.changeSecret(as(alice), ptr(validSecret), ptr(newSecret)); err != nil {
		t.Fatal(err)
	}
	wantEvents(t, f.events,
		"FindSession", "FindSecretByID", "ChangeSecret", "FindSession", "FindSecretByID", "ChangeSecret", "FindSession", "FindSecretByID", "ChangeSecret")
	if len(f.limiter.limits) != 1 || f.hasher.hashed != 1 || len(f.hasher.verified) != 3 {
		t.Errorf("試行 %d回、計算 %d回、照合 %d回", len(f.limiter.limits), f.hasher.hashed, len(f.hasher.verified))
	}
```

`f.accounts.stale = 2` は、「置き換えようとしたら、別の要求が先に変えていた、ということが2回続く」という指定です。本物のデータベースで同じことを起こすには、2つの要求のタイミングを2回続けて合わせなければなりません。

時間も同じです。`fixture` が時計の役をするので、`f.now` を30日進めれば、30日後の動きを確かめられます。[時計を外から受け取る](05-usecase.md#時計と乱数は外から受け取る)設計が、ここで効いています。

観察記録の [O-21](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-21) は、この分け方を「助け」として記録しています。

## 入力側のアダプター: 読み方と、応答の形

ハンドラーのテストは、入力ポートを替えます。入力ポートは `Execute` を1つ持つだけなので、偽の実装は数行です。

[httpapi/fakes_test.go の fakeChangeSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/fakes_test.go#L170-L180)

```go
type fakeChangeSecret struct {
	calls int
	in    inport.ChangeSecretInput
	err   error
}

func (f *fakeChangeSecret) Execute(_ context.Context, in inport.ChangeSecretInput) error {
	f.calls++
	f.in = in
	return f.err
}
```

[httpapi/secret_test.go の TestChangeSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/httpapi/secret_test.go#L64-L78)

```go
// AUTH-36: 秘密の変更。資格は、Cookie から取り出す。長さ 0 の値は、ないものと、見分ける(AUTH-37)。
func TestChangeSecret(t *testing.T) {
	f := newFixture(t)
	rec := f.do(as(request("PUT", "/api/secret", `{"current":"","new":" 新しい "}`), "alice"))
	wantJSON(t, rec, http.StatusOK, `{}`)
	wantNoCookie(t, rec.Header())
	if f.change.in.Caller != callerOf("alice") {
		t.Errorf("要求に伴うものが違う: %+v", f.change.in.Caller)
	}
	wantPtr(t, "current", f.change.in.Current, ptr(""))
	wantPtr(t, "new", f.change.in.New, ptr(" 新しい "))
	f.do(as(request("PUT", "/api/secret", `{"new":null}`), "alice"))
	wantPtr(t, "current", f.change.in.Current, nil)
	wantPtr(t, "new", f.change.in.New, nil)
}
```

確かめているのは、パスワードが正しいかどうかではありません。**JSON の値が、そのままの形で入力ポートに渡ったか**です。前後の空白も、長さ0の値も、変えずに渡しています。

パスワードの規則が変わっても、このテストは変わりません。逆に、JSON の項目の名前を変えると、落ちるのはこの層のテストと `apptest` です。

## 保管のアダプター: 約束を、本物で確かめる

`pgstore` のテストは、本物の PostgreSQL を使います。`make server-test` が、テスト用のコンテナを新しく作り、終わったら消します。

[pgstore/secrets_test.go の同時の変更](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets_test.go#L253-L261)

```go
// AUTH-40: 同じ秘密で確かめた、同時の変更のうち、置き換えるのは、1つである。ほかは、秘密が変わっていたことになる。
func TestChangeSecretConcurrently(t *testing.T) {
	s := openTestStore(t)
	_, user := mustRegister(t, s)
	_, keep := mustLogin(t, s, nil, user.ID, farFuture)
	wantOneReplaced(t, s, user.ID, outport.SecretStale, func(replacement domain.StoredSecret) (outport.SecretReplacement, error) {
		return s.ChangeSecret(ctx, user.ID, keep.ID, testSecret, replacement)
	})
}
```

8つの要求を同時に始め、置き換えるのは1つだけで、残りは `SecretStale` になることを確かめます。これは `outport.Accounts` のコメントに書かれた約束です。守っているのは SQL とデータベースのロックなので、偽物のデータベースでは確かめられません。

SQLite のような、手軽なデータベースで代用する案もありました。ca-chat-app は、2つのデータベースで同じように動く SQL を保つ負担があることなどから、採りませんでした([ADR-0004](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0004-message-and-conversation-storage.md)「検討した代替案」)。

## 偽の実装は、約束の写しにすぎない

ここに落とし穴があります。ユースケースのテストが使う `fakeStore` は、`pgstore` ではありません。**「`outport.go` の約束どおりに動くはずのもの」を、手で真似ただけ**です。

```mermaid
flowchart TD
  O["outport.go の<br>操作の約束"]
  F["偽の実装"] -->|"約束を真似る"| O
  P["pgstore"] -->|"約束を守る"| O
  UT["usecase のテスト"] -->|"約束どおりなら<br>手順が正しいか"| F
  PT["pgstore のテスト"] -->|"本当に<br>約束どおりか"| P
```

`pgstore` が約束を破っても、ユースケースのテストは通り続けます。だから、両方のテストが要ります。そして両者をつなぐのが、コメントに書いた約束です。約束を変えたらアダプターのテストも変える、という決まり([ADR-0001](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0001-server-implementation-and-layers.md)「帰結」)は、このためにあります。偽の実装の真似方も、合わせて直します。

## apptest: 全部つないで、動かす

最後に、本物どうしをつなぎます。`apptest` は、ca-chat-app の文書が「通しのテスト」と呼ぶものです。成果物と同じ `app.New` を使い、HTTP で要求を送ります。替えるのは、外部へのメールの送信だけです。

[apptest/secret_test.go の TestChangeSecret の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/apptest/secret_test.go#L167-L185)

```go
// AUTH-36、AUTH-26: 操作した端末のログイン状態は、変わらず、配信の接続も、閉じない。ほかの端末のものは、無効になる。
func TestChangeSecret(t *testing.T) {
	e := newChatEnv(t)
	other := e.login(e.alice)
	own, otherStream := e.stream(e.alice), e.stream(other)

	body := jsonBody(t, map[string]string{"current": testSecret, "new": newSecret})
	resp, header := e.send("PUT", "/api/secret", e.alice, body, http.Header{"X-Chat-Client": {"1"}})
	wantOK(t, resp, `{}`)
	if len(header.Values("Set-Cookie")) != 0 {
		t.Errorf("秘密の変更の応答で、Cookie を変えた")
	}
	wantSessionEnded(t, otherStream)
	wantError(t, e.do("GET", "/api/session", other, ""), http.StatusUnauthorized, "login_required")
	wantOK(t, e.do("GET", "/api/session", e.alice, ""), e.alice.profile(t))
	sent := e.mustSendTo(e.bob, e.alice, "変更の後")
	if got := receive(t, own); got != sent {
		t.Errorf("操作した端末に、届かない: %+v", got)
	}
```

[全層を通して読んだ資料の (b)](10-follow-a-request.md#b-パスワードの変更から接続の終了まで) で追った流れが、そのままテストになっています。2つの端末で接続し、片方でパスワードを変え、もう片方の接続が閉じることを見ます。

このテストにしか確かめられないことが、3つあります。

- **つなぎ方。** `Subscribe` と `Logout` に、同じ `memdelivery` を渡しているか。
- **層をまたぐ順。** 「読み取れない要求の拒否」はハンドラー、「ログインの確認」はユースケースにあります。どちらが先かは、片方の層だけでは分かりません。
- **約束の食い違い。** 偽の実装の真似方が間違っていても、ここでは本物どうしをつなぐので、食い違いが表に出ます。

### なぜ、全部を apptest で確かめないのか

遅く、落ちたときに原因の場所が分かりにくいからです(解釈)。サーバーのテストを1度動かしたときの時間を並べます。

| パッケージ | テスト関数の数 | 時間 |
|---|---|---|
| `domain` | 30 | 0.01秒未満 |
| `usecase` | 109 | 0.1秒未満 |
| `httpapi` | 67 | 約1.7秒 |
| `pgstore`(`sqldb` を除く) | 72 | 約7秒 |
| `apptest` | 48 | 約12秒 |

2027-01-02 に、`v0.1.0` の写しで、`go test` を `-race` なしで動かした1回の値です。時間は機械によって変わります。比べ方の目安として見てください。

ユースケースのテストは、数が最も多いのに、一瞬で終わります。起こりうる分岐は速い層で細かく確かめ、`apptest` では、つながっていることを確かめる。この割り振りができるのは、層の境目があるからです。

画面からデータベースまでを通す E2E テストは、さらに少なく、1つの流れだけです(ADR-0006「決定」)。[テストの道具](../06-quality-and-tools/01-test-tools.md#playwright-ブラウザを操作する)で扱います。

## わざと誤りを入れてみる

割り振りが本当に働いているかを、`v0.1.0` の写しに誤りを1つずつ入れて確かめました(2027-01-02)。サーバーのテストをすべて動かし、どのパッケージが落ちたかを記録したものです。

| 入れた誤り | 落ちたパッケージ |
|---|---|
| `ChangeSecret` が、`Terminate` を呼ばない | `usecase`、`apptest` |
| 参加者かどうかを確かめない | `usecase`、`apptest` |
| 「見つからない」を、404 ではなく 403 で返す | `httpapi`、`apptest` |
| パスワードを置き換える SQL が、以前の値との一致を見ない | `pgstore`、`apptest` |
| `memdelivery` が、ロックを持ったまま口を呼ぶ | `memdelivery` だけ |

読み取れることが3つあります。

- **誤りのある層のテストが落ちている。** パッケージの名前を見れば、どこを直すかが分かります。
- **4行目で、`usecase` のテストは通っている。** 偽の実装は約束どおりに動き続けるからです。約束を守れていないのは `pgstore` だと、はっきり分かれます。
- **5行目は、`apptest` でも見つからない。** 今の口は、呼ばれた中で登録も解除もしないので、止まらずに動いてしまいます。「[何をされても止まらない](08-outbound-adapters-others.md#ロックを持ったまま外のコードを呼ばない)」という約束は、その約束のためのテストでしか確かめられません。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| 偽の実装を作るライブラリや、表明のライブラリを使う | 依存物を、用途を絞ったものにする。標準の仕組みで足りる | ADR-0001「決定」、ADR-0006「決定」 |
| 共通のテストの補助を、1つのパッケージにまとめる | どの層にも属さないパッケージが要る。小さな重複を選んだ | 観察記録 [O-6](../../../../ca-chat-app/blob/v0.1.0/docs/observations.md#o-6) |
| テストの間でデータを消す操作を、アプリに設ける | テストのためだけの操作を、アプリが持つことになる | ADR-0006「検討した代替案」 |

2行目は「妨げ」として記録されています。同じ形の補助が3か所にあり、層の決まりのために、まとめられませんでした。

データを消さない代わりに、`pgstore` と `apptest` のテストは、実行ごとに違う識別子や連絡先を使います。ほかのテストのデータが残っていても、影響を受けません。

## 動かしてみる

ca-chat-app の README「[端末を用意する](../../../../ca-chat-app/blob/v0.1.0/README.md)」が済んでいれば、次の1行で、速い2つの層だけを動かせます。データベースは要りません。

```text
docker compose --profile check run --rm --no-deps go go test ./internal/domain/ ./internal/usecase/
```

サーバーのテストをすべて動かすなら、`make server-test` です。テスト用の PostgreSQL の用意と後始末も、まとめて行います。

## つまずきやすい点

- **`events` に出てこない操作がある。** 偽の実装のうち、計数、計算、記録、乱数は `noteEvent` を呼びません。呼ばれたことは、別の項目(`f.limiter.limits` など)で確かめています。
- **`f.now` は、止まった時計。** 自分で進めるまで、何度読んでも同じ時刻です。`nowCalls` で、時計を1度しか読んでいないことも確かめています。
- **偽の実装が複雑になったら、疑う。** `fakeAccounts` は、秘密の置き換えや申し込みの保管まで真似るので、600行を超えるファイルになっています。真似る量が増えるほど、真似方を間違える余地も増えます(解釈)。
- **1度通っただけでは、同時の要求に強いとは言えない。** 並行に関わるテストは、タイミングに左右されます。`make server-test` は、並行の誤りを検出する `-race` も付けます。

## 確認問題

**問1.** `ReadHistory` が参加者かを確かめ忘れました。見つけるのは、`httpapi`、`usecase`、`pgstore` のうち、どのテストですか。

<details>
<summary>答え</summary>

`usecase` のテストです。参加者かどうかの判定は、ユースケースにあるためです。

`httpapi` のテストは、入力ポートが偽の実装なので、判定が抜けても分かりません。`pgstore` は、もともと参加者かを確かめない約束です。

</details>

**問2.** ユースケースのテストで、`fakeStore` の代わりに本物の `pgstore` を使うと、何を失いますか。

<details>
<summary>答え</summary>

速さのほかに、次のものを失います。

- 失敗を好きな時に起こすこと。「保管に失敗したら、配信しない」を確かめるには、ちょうど保管の時だけデータベースを止めなければなりません
- 呼ばれた順の確認

また、`usecase` のテストから `pgstore` を `import` することになるので、構造の検査が止めます。

</details>

**問3.** `outport.MessageStore` の `Save` の約束に、「本文が空なら保管しない」と書き加えました。コメントのほかに、何を変えますか。その前に、考えることはありませんか。

<details>
<summary>答え</summary>

変えるなら、`pgstore` の実装とテスト、`fakeStore` です。

ただし、本文が空かどうかは規則による判定なので、保管の操作には置きません([ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md)「決定」)。`Save` に渡る `domain.Draft` の本文は、`NewBody` を通ったものです。約束を変える前に、置き場所を考え直します。

</details>

## 次に読む資料

[得たものと、払ったもの](13-tradeoffs.md)

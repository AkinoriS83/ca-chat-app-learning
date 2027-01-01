# トランザクションとロック

## この資料で分かること

- 同時に届いた要求が、データベースの中でどう待ち合うか
- `WHERE` の条件を1つ足すだけで、割り込みに気付ける理由
- `FOR UPDATE`、`FOR SHARE`、`ON CONFLICT` の使い分け
- デッドロックが起こる形と、起こさないための順序

先に読む資料: [PostgreSQL と pgx](04-postgresql-and-pgx.md)、[判定と書き込みの間に、割り込まれたら](../02-clean-architecture/05-usecase.md#判定と書き込みの間に割り込まれたら)

どこで何を判定するか(規則はユースケース、前提の確認は保管の操作)は、[ユースケースの資料](../02-clean-architecture/05-usecase.md#判定と書き込みの間に割り込まれたら)で説明しました。この資料では、前提の確認が**なぜ効くのか**を、PostgreSQL の側から見ます。

PostgreSQL の文書への参照は、どれも 19 のもので、2027-01-02 に確かめました。「試した結果」と書いたものは、`postgres:19.0-bookworm` に `v0.1.0` の表を作り、2つの接続から `v0.1.0` と同じ趣旨の文を送って、同じ日に確かめたものです。

## トランザクション: まとめて確定する

`BEGIN` から `COMMIT` までの書き込みは、**すべて残るか、すべてなかったことになるか**のどちらかです。途中の状態は、ほかの接続から見えません([3.4. Transactions](https://www.postgresql.org/docs/19/tutorial-transactions.html))。

Go のコードで範囲を区切る `InTx` は、[保管のアダプター](../02-clean-architecture/07-outbound-adapter-pgstore.md#確定の範囲)で見ました。

確定したものは、サーバーが異常終了しても残ります。PostgreSQL は既定で、ディスクへ書き出してから「確定した」と答えるためです。ca-chat-app は、この設定(`fsync`、`synchronous_commit` など)を緩めないと決めています([ADR-0004](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0004-message-and-conversation-storage.md)「決定」)。「送信が完了した」と表示されたメッセージは、失われません。

`BEGIN` を書かない文は、1つの文だけで1つのトランザクションになります。`FindSession` のような読み取りや、1文だけの書き込みがそうです。

## READ COMMITTED: 文ごとに、確定したものを見る

複数のトランザクションが同時に動くとき、互いの書き込みがどう見えるかを決めるのが、分離レベルです。ca-chat-app は既定の READ COMMITTED を使います。決まりは2つです([13.2.1. Read Committed Isolation Level](https://www.postgresql.org/docs/19/transaction-iso.html#XACT-READ-COMMITTED))。

**読むだけの文は、待たない。** 文を始めた時点で確定しているものを見ます。ほかのトランザクションが書きかけのものは見えません。

**書き換える文は、待って、見直す。** 書き換えようとした行を、ほかのトランザクションが先に書き換えていると、終わるまで待ちます。相手が確定したら、**新しくなった行で `WHERE` の条件をもう一度確かめます**。まだ当たれば書き換え、当たらなければ何もしません。

2つ目が、この資料の中心です。

### 条件を1つ足すと、割り込みに気付ける

2つの端末で、同時にパスワードを変えたとします。どちらも、現在のパスワード(`old`)の照合に通っています。

[pgstore/secrets.go の updateSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets.go#L57-L58)

```go
	// 同時に、同じ行を書き換えようとしたトランザクションは、先のものが終わるまで待ち、書き換えた後の値で、条件を評価し直す。
	updateSecret = `UPDATE users SET secret = $3 WHERE id = $1 AND secret = $2`
```

```mermaid
sequenceDiagram
  participant A as 端末 A の<br>トランザクション
  participant DB as users の行
  participant B as 端末 B の<br>トランザクション
  A->>DB: UPDATE … SET secret = new1<br>WHERE secret = old
  Note over DB: A がロックを持つ
  B->>DB: UPDATE … SET secret = new2<br>WHERE secret = old
  Note over B: 待つ
  A->>DB: COMMIT
  Note over DB: secret は new1
  DB-->>B: 条件を見直す。<br>secret = old に当たらない
  Note over B: 0 行。<br>SecretStale を返す
```

試した結果も、このとおりでした。B は A の確定まで待ち、変わった行は0で、残った値は `new1` でした。

`AND secret = $2` がなければ、B は `new1` を `new2` で上書きします。A の利用者には「変更した」と伝えたのに、その値ではログインできなくなります。

読んだときの値を条件に入れ、変わっていたら書かない。この形は、一般に楽観的ロックと呼ばれます。版の番号を使うことが多いのですが、ここではパスワードの計算した値をそのまま比べています。計算のたびに違う値になるので、番号の代わりになります([ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md)「決定」)。

### 1度きりの資格

登録のリンクを、同時に2回開かれたとします。利用者を作れるのは、1回だけでなければなりません。

[pgstore/accounts.go の deleteApplication](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/accounts.go#L51-L52)

```go
	// 同時に、同じ行を除こうとしたトランザクションは、先のものが終わるまで待ち、先のものが確定すれば、除けない。
	deleteApplication = `DELETE FROM applications WHERE token_hash = $1 RETURNING contact`
```

仕組みは同じです。後から来た `DELETE` は待ち、先のものが確定すると、行がもうないので0行になります。先のものが取り消されれば、行は残っているので、後のものが消せます。

**「消せた人だけが、先へ進める」**という形です。専用の「使用済み」の印も、先にロックを取る文も要りません。

## 新しい行がぶつかるとき: ON CONFLICT

まだない行は、ロックできません。2人が同時に最初のメッセージを送り合うと、どちらも「会話はまだない」と見て、入れようとします。

止めるのは `UNIQUE` 制約です。ただし、そのまま `INSERT` すると、後のほうはエラーになります。トランザクションの中でエラーが起きると、続く文はすべて断られ、取り消すしかありません。

`ON CONFLICT` は、ぶつかったときの動きを文の中で決めます([INSERT](https://www.postgresql.org/docs/19/sql-insert.html))。ca-chat-app は2つを使い分けます。

| 書き方 | 意味 | 使う場面 |
|---|---|---|
| `DO NOTHING` | 何もしない。エラーにもしない | 会話、メッセージ、利用者 |
| `DO UPDATE SET …` | あるものを置き換える | 申し込み。新しいリンクを送ったら、前のリンクを使えなくする |

相手がまだ確定していないときは、どうなるでしょうか。試した結果、`DO NOTHING` も**相手の確定を待って**から、0行で終わりました。待った後で、会話は1つだけ残っています。

`EXCLUDED.token_hash` の `EXCLUDED` は、「入れようとして、ぶつかった行」を指す名前です。

どの制約に当たったかを知りたいときは、もう一手間かかります。`insertUser` は、メールアドレスと識別名のどちらに当たっても0行です。そこで、`CompleteRegistration` はメールアドレスの利用者を引き直して見分けています([accounts.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/accounts.go#L148-L156))。

## 順番に通す: FOR UPDATE

メッセージの順序(`position`)は、会話の中の最大に1を足して決めます。

[pgstore/pgstore.go の lockConversation と insertMessage](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L74-L83)

```go
	// 会話の行を、ロックして引く。同じ会話への、同時の保管を、順に行わせる。
	lockConversation = `SELECT id FROM conversations WHERE user_low = $1 AND user_high = $2 FOR UPDATE`

	// 順序は、その会話の順序の最大に、1を加えて決める。会話の行を、ロックした後に、実行する。
	// 送信の制約に当たれば(同じ送信者の、同じ送信の識別子のメッセージが、既にあれば)、何もしない。
	insertMessage = `
INSERT INTO messages (conversation_id, position, sender_id, send_id, body, sent_at)
SELECT $1, COALESCE(MAX(position), 0) + 1, $2, $3, $4, $5 FROM messages WHERE conversation_id = $1
ON CONFLICT (sender_id, send_id) DO NOTHING
RETURNING position, sent_at`
```

同じ会話に2通が同時に来ると、どちらも「今の最大は5」と読み、どちらも6を入れようとします。

`SELECT … FOR UPDATE` は、読んだ行にロックを取り、トランザクションが終わるまで持ち続けます。同じ行に `FOR UPDATE` を取ろうとした相手は、そこで待ちます([13.3.2. Row-Level Locks](https://www.postgresql.org/docs/19/explicit-locking.html#LOCKING-ROWS))。

| | 試した結果 |
|---|---|
| `FOR UPDATE` がない | 後のものは、先の確定を待ってから `duplicate key value violates unique constraint "messages_pkey"` のエラー |
| `FOR UPDATE` がある | 後のものは、`FOR UPDATE` で待つ。確定した後に最大を読み直し、2 になる |

ロックがなくても、順序は重複しません。主キーが止めるからです。ただし利用者から見ると、**片方の送信が失敗します**。制約は誤りを防ぎ、ロックは誤りを起こさずに済ませます。役割が違うので、両方要ります(解釈)。

ロックを取る相手が、メッセージではなく**会話の行**なのも大事な点です。これから入れるメッセージの行は、まだないのでロックできません。代わりに、必ずある1つの行を順番待ちの札として使っています。別の会話への送信は、別の行なので待ちません。

`lockConversation` で待った後、次の文である `insertMessage` が最新の最大を読めるのは、READ COMMITTED が文ごとに見直すからです。最大を求めることとロックを取ることを1つの文にまとめると、この順序が成り立ちません(解釈)。

## 書き換えないが、変えられたくない: FOR SHARE

ログインは、利用者の行を書き換えません。入れるのはログイン状態の行です。それでも、照合した後にパスワードが変わっていないことを確かめる必要があります。

条件を付けて読むだけでは足りません。試した結果を並べます。どちらも、ログインが先、パスワードの変更が後です。

| ログインの側 | 変更の側 | 残ったもの |
|---|---|---|
| 条件を付けて**読むだけ** | 待たずに進む。まだ見えないログイン状態は消せない | 古いパスワードで作ったログイン状態が**残る** |
| 条件と `FOR SHARE` を付けて読む | ログインの確定を待つ。見えるようになったログイン状態を消す | 残らない |

1行目がまさに避けたい結果です。パスワードを変えて他人を締め出したつもりが、すれ違いで入られています。

[pgstore/sessions.go の lockUserWithSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L35-L37)

```go
	// 利用者の行に、共有の排他を取る。秘密の書き換えは、この排他が解かれるまで待つ。確定していない書き換えがあれば、
	// それを待ち、書き換えた後の値で、条件を評価し直す(ADR-0014)。
	lockUserWithSecret = `SELECT 1 FROM users WHERE id = $1 AND secret = $2 FOR SHARE`
```

`FOR SHARE` は「変えないでほしい」というロックです。`UPDATE` は待たせますが、`FOR SHARE` どうしは待たせません。同じ人が2台の端末から同時にログインしても、互いに待つことはありません。

| 先に持っているもの | `FOR SHARE` | `UPDATE`(パスワードの変更) | `SELECT` |
|---|---|---|---|
| `FOR SHARE`(ログイン) | 待たない | 待つ | 待たない |
| `UPDATE`(パスワードの変更) | 待つ | 待つ | 待たない |

文書の[行ロックの表](https://www.postgresql.org/docs/19/explicit-locking.html#LOCKING-ROWS)から、ca-chat-app に出てくるものを抜き出しました。ふつうの `SELECT` は、行ロックを待ちません。履歴の読み取りが、送信に待たされることはありません。

### 外部キーも、ロックを取る

`sessions.user_id` は外部キーなので、`INSERT` は利用者の行に弱いロック(`FOR KEY SHARE`)を取ります。相手の行が消されたり、キーが変わったりしないようにするためです。ADR-0014 が、外部キーの確認として扱っているものです。

それならパスワードの変更も止まりそうですが、止まりません。表の1行目の実験で、変更が待たずに進んだとおりです。`FOR KEY SHARE` が止めるのは、行の削除と、`UNIQUE` な索引のある項目の書き換えだけです(同文書)。`secret` は、そのような項目ではありません。

一方、`contact` には `UNIQUE` があります。メールアドレスの変更は強いロックを取るので、外部キーの確認ともぶつかります。次に見るデッドロックで、この違いが効いてきます。

## デッドロック: 取る順をそろえる

2つのトランザクションが、互いに相手の持つロックを待つと、どちらも進めません。これがデッドロックです。

ログインの処理が、もし「前のログイン状態を消してから、利用者の行をロックする」順だったら、どうなるでしょうか。

```mermaid
sequenceDiagram
  participant L as ログイン(逆の順)
  participant C as パスワードの変更
  L->>L: sessions の行を消す<br>(ロックを持つ)
  C->>C: users の行を書き換える<br>(ロックを持つ)
  C--xL: sessions の行を消したい<br>→ ログインを待つ
  L--xC: users の行を FOR SHARE<br>→ 変更を待つ
  Note over L,C: どちらも進めない
```

試した結果、約1秒後に一方が `deadlock detected` のエラーで終わり、もう一方は先へ進みました。PostgreSQL は、ロックを待って1秒たつと(`deadlock_timeout` の既定)、輪になっていないかを調べ、輪があれば一方を取り消します。**どちらが取り消されるかは、当てにできません**([13.3.4. Deadlocks](https://www.postgresql.org/docs/19/explicit-locking.html#LOCKING-DEADLOCKS))。

いちばんの対策は、どの処理も同じ順にロックを取ることです(同文書)。ca-chat-app は順を決めています(ADR-0014「決定」の「排他を取る順」)。

> 利用者の行が先。その利用者のログイン状態と、再設定の申し込みは後。

[pgstore/sessions.go の ReplaceSession の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go#L69-L90)

```go
// ReplaceSession は、秘密が一致する場合に、old があれば、除き、新しいログイン状態を作る。約束は、outport.Sessions にある。
//
// 利用者の行の排他を、ログイン状態の行に触れる文より、先に取る。秘密を置き換える操作と、取る順を揃えるためである(ADR-0014)。
func (s *Store) ReplaceSession(ctx context.Context, old *domain.SessionID, token domain.TokenHash, user domain.UserID, expected domain.StoredSecret, expiresAt time.Time) (domain.Session, bool, error) {
	var (
		id     string
		stored time.Time
	)
	err := s.db.InTx(ctx, func(tx *sqldb.Tx) error {
		var one int
		current, err := tx.QueryRow(ctx, lockUserWithSecret, string(user), expected.String()).Scan(&one)
		if err != nil {
			return fmt.Errorf("pgstore: 利用者の秘密を確かめられなかった: %w", err)
		}
		if !current {
			return errNotCreated
		}
		if old != nil {
			if _, err := tx.Exec(ctx, deleteSession, old.String()); err != nil {
				return fmt.Errorf("pgstore: 以前のログイン状態を除けなかった: %w", err)
			}
		}
```

順序の決まりは、コードの形からは読み取れません。文を入れ替えても、コンパイルも、1つずつ動かすテストも通ります。そこで、関数のコメントに理由が書いてあります。**SQL の順を変える前に、必ずコメントを読んでください。**

### 例外のように見える順

メールアドレスを置き換える `ReplaceContact` は、次の順です。

1. メールアドレスの変更の申し込みを消す。
2. 利用者の行を書き換える。
3. 再設定の申し込みを消す。

利用者の行が最初ではありません。1を先にしているのは、`contact` の書き換えが外部キーの確認ともぶつかるためです。利用者の行を先に取ると、申し込みを保管する処理と順が逆になることがあります。

3が2の後なのは、別の理由です。再設定の申し込みの保管は、`FOR SHARE` で利用者の行を押さえています。2はその確定を待つので、**待った後に消せば、待っている間に保管された申し込みも消せます**。先に消すと、まだ見えないものを取りこぼします([contacts.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/contacts.go#L78-L81))。

## 送り直しを見分ける

送信の要求が届き、保管も済んだのに、応答だけが届かないことがあります。利用者は、もう一度送ります。サーバーが新しいメッセージとして扱えば、同じ文が2つ並びます。

クライアントは、送信ごとに識別子(`sendId`)を決め、送り直しにも同じものを使います。`UNIQUE (sender_id, send_id)` が、2つ目を止めます。一般に冪等キーと呼ばれる方法です。

```mermaid
flowchart TD
  A["会話を入れる<br>あれば何もしない"] --> B["会話の行をロック"]
  B --> C["メッセージを<br>入れる"]
  C -->|"入った"| D["確定する<br>created = true"]
  C -->|"同じ送信がある"| E["取り消す"]
  E --> F["最初の<br>メッセージを<br>引いて返す<br>created = false"]
```

送り直しには、最初に保管したメッセージを、エラーではなく成功として返します。利用者から見れば、送信は1回で済んでいるからです。配信は `created` が `true` のときだけ行うので、相手に2回届くこともありません。

取り消してから引き直す理由は、[保管のアダプター](../02-clean-architecture/07-outbound-adapter-pgstore.md#取り消すためにエラーを返す)で見ました。

見分けるのは、送信者と識別子だけです。同じ識別子で本文を変えて送っても、返るのは最初のメッセージです。

## 短く持つ

ロックは、トランザクションが終わるまで外れません。途中で外す方法は、ふつうありません。そのため、トランザクションの中で時間のかかることをしない、という原則があります。

ca-chat-app のトランザクションの中には、SQL のほかに何もありません。パスワードの計算も、メールの送信も、外に出しています。形のうえでも守られています。トランザクションを始める `InTx` は `pgstore` の中だけで使われ、ユースケースからは見えないので、**間に計算や送信を挟みようがありません**(解釈)。

待つ側にも備えがあります。SQL には要求の `ctx` を渡しているので、相手が接続を切れば、待つのをやめて取り消します([database/sql「DB.BeginTx」](https://pkg.go.dev/database/sql#DB.BeginTx)。2027-01-02 に確認)。

## 試してみる

使い捨ての PostgreSQL で、待ち合いを自分の目で見られます。ca-chat-app のデータには触れません。

```text
docker run -d --rm --name pg-practice --network none -e POSTGRES_HOST_AUTH_METHOD=trust postgres:19.0-bookworm
docker exec -it pg-practice psql -U postgres
```

ターミナルを2つ開き、それぞれで2行目を実行します。表は、どちらか一方で作ります。

<!-- 引用ではない -->
```sql
CREATE TABLE demo (id INT PRIMARY KEY, secret TEXT);
INSERT INTO demo VALUES (1, 'old');
```

次の順に打ちます。

| 順 | ターミナル A | ターミナル B |
|---|---|---|
| 1 | `BEGIN;` | |
| 2 | `UPDATE demo SET secret = 'new1' WHERE id = 1 AND secret = 'old';` | |
| 3 | | `UPDATE demo SET secret = 'new2' WHERE id = 1 AND secret = 'old';` |
| 4 | `COMMIT;` | |

3で B が止まり、4の直後に `UPDATE 0` と出ます。`AND secret = 'old'` を除いてもう一度試すと、`UPDATE 1` になり、A の書き込みが消えます。2回目の前に、`UPDATE demo SET secret = 'old';` で戻してください。

終わったら `docker stop pg-practice` で止めます。データも一緒に消えます。

自動テストでの確かめ方は、[whileOpen](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets_test.go#L292-L320) にあります。先のトランザクションを開いたまま後の操作を始め、**待つこと**を確かめてから確定します。「たまたま重なるのを期待して何度も動かす」のとは違い、毎回同じ重なり方を作れます。

## なぜこうしたか

出所は、ADR-0014 と ADR-0004 の「検討した代替案」です。

| 採らなかった案 | 理由 |
|---|---|
| 分離レベルを上げ、データベースに競合を見つけさせる | 競合がエラーで返り、やり直す仕組みが要る。「満たさなかった結果は種類で返す」という決まりに合わない |
| ログイン状態を作った後に、パスワードを引き直して確かめる | すれ違いが残る。止めるには、結局同じロックが要る |
| 利用者に版の番号を持たせる | 計算した値が番号の代わりになる。比べる項目が増えたら候補になる |
| サーバーのメモリでロックする | サーバーが2台になると効かない |
| 識別名の変更で、利用者の表全体をロックする | 変更の間、ほかの利用者の書き込みも待つ |

## つまずきやすい点

- **先に調べた結果は、書くときの保証にならない。** ユースケースが識別名の空きを調べるのは、早く断るためです。最後に守るのは制約です。
- **`UPDATE 0` はエラーではない。** 変わった行の数を見なければ、割り込まれたことに気付けません。`Exec` が返す `affected` を捨てている場所では、0でもよい理由を確かめてください。
- **1つずつ動かすテストでは、ロックの誤りは見つからない。** `FOR UPDATE` を消しても、落ちるテストは1つだけでした([練習6](../02-clean-architecture/14-exercises.md#練習6-誤りを見つけるテストを当てる))。
- **テーブルロックの `SHARE` と、行の `FOR SHARE` は別のもの。** 文書には似た名前が並びます。ca-chat-app の操作の SQL が明示的に取るのは、行のロックだけです。

## 次に読む資料

[メールとログ](06-mail-and-logging.md)

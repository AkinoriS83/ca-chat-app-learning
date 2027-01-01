# 保管のアダプター: pgstore

## この資料で分かること

- 1つの型が、3つの出力ポートを実装している理由
- ドメインの値と、表の行を行き来する書き方
- SQL を発行する部分(`sqldb`)を分け、型で何を防いでいるか
- トランザクションの範囲と、書き込む時の3つの確認を、SQL でどう実現しているか

先に読む資料: [入力側のアダプター](06-inbound-adapters.md)、[入力ポートと出力ポート](04-ports.md#操作の約束)

## 出力側のアダプター

出力側のアダプターは、出力ポートを実装する部品です。`import` してよい層は `outport` と `domain` です。入力側と違い、ドメインの型が見えます。ドメインの値を保存し、作り直すことが仕事だからです。

[pgstore](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/pgstore) は、データを PostgreSQL に保管します。6つの出力側のアダプターの中で最も大きく、出力ポートの操作44のうち29を受け持ちます。

この資料では、SQL の文法やロックの仕組みには深入りしません。層から見て「何がどこにあるか」を追います。PostgreSQL の側の話は [PostgreSQL と pgx](../03-server/04-postgresql-and-pgx.md) と [トランザクションとロック](../03-server/05-transactions-and-locking.md) で扱います。

## 1つの型が、3つのポートを実装する

[pgstore/pgstore.go の Store](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L123-L128)

```go
// Store は、outport.MessageStore、outport.Accounts、outport.Sessions を実装する。
type Store struct {
	db *sqldb.DB
}

var _ outport.MessageStore = (*Store)(nil)
```

`outport.Accounts` と `outport.Sessions` の確認は、それぞれ `accounts.go` と `sessions.go` にあります。

ユースケースから見ると、3つは別のものです。`ReadHistory` が受け取る保管のポートは `Sessions` と `MessageStore` だけで、`Accounts` には触れられません。必要なものだけを見せるために、ポートは分けてあります(解釈)。

一方、実装する側は分けられません。次の操作を見てください。

| 操作 | 属するポート | 触れる表 |
|---|---|---|
| `ChangeSecret` | `Accounts` | 利用者、ログイン状態 |
| `CompleteReset` | `Accounts` | 利用者、再設定の申し込み、ログイン状態 |
| `ReplaceSession` | `Sessions` | 利用者、ログイン状態 |

パスワードの置き換えとログイン状態の削除は、両方済むか、両方済まないかのどちらかでなければなりません。同じトランザクションで行うには、同じ接続を使う1つの部品が要ります。ADR-0004 は、保管のアダプターを1つと決めています([ADR-0004](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0004-message-and-conversation-storage.md)「決定」)。

**ポートの分け方は使う側の都合、アダプターの分け方は実現する側の都合**で決まります(解釈)。数をそろえる必要はありません。

ファイルは、対象ごとに分けています。

| ファイル | 対象 |
|---|---|
| [pgstore.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go) | 会話とメッセージ。開く処理と、表の作成 |
| [accounts.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/accounts.go) | 利用者、登録の申し込み |
| [secrets.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets.go) | 再設定の申し込み、パスワードの置き換え |
| [contacts.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/contacts.go) | 連絡先の変更の申し込み、連絡先の置き換え |
| [sessions.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go) | ログイン状態 |
| [sqldb/](../../../../ca-chat-app/tree/v0.1.0/server/internal/adapter/pgstore/sqldb) | SQL を発行する口 |

## 操作の形: 取り出す、問い合わせる、再現する

読む操作は、ほとんどが同じ形です。

[pgstore/accounts.go の FindApplication](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/accounts.go#L108-L122)

```go
// FindApplication は、資格の計算した値に当たる申し込みを返す。
func (s *Store) FindApplication(ctx context.Context, token domain.TokenHash) (domain.Application, bool, error) {
	var (
		contact   string
		expiresAt time.Time
	)
	found, err := s.db.QueryRow(ctx, selectApplication, token[:]).Scan(&contact, &expiresAt)
	if err != nil {
		return domain.Application{}, false, fmt.Errorf("pgstore: 申し込みを引けなかった: %w", err)
	}
	if !found {
		return domain.Application{}, false, nil
	}
	return domain.Application{Contact: domain.RestoreContact(contact), ExpiresAt: expiresAt.UTC()}, true, nil
}
```

1. ドメインの値から、SQL に渡す値を取り出す(`token[:]`)。
2. 問い合わせて、Go の基本の型の変数に読む。
3. [再現のための関数](03-domain.md#再現-保管した値を検証せずに戻す)で、ドメインの値を作り直す(`RestoreContact`)。

アダプターがドメインの型について使ってよいのは、**値の取り出しと再現だけ**です(ADR-0001「決定」)。`NewContact` のような検証の関数も呼べますが、呼びません。`import` の検査では見分けられないので、レビューで確かめます。

**期限を比べていない**ことにも注目してください。期限を過ぎた申し込みも、そのまま返します。`ExpiresAt` を見て断るのはユースケースです。「なかった」ことは、エラーではなく `found` で伝えます。

エラーの文面には、何に失敗したかだけを書き、連絡先などの値を入れません。失敗の文面は記録に出るためです(CMN-04)。

## SQL を発行する口: sqldb

`pgstore` は、`database/sql` を直接は使いません。下位のパッケージ `sqldb` を通します。`database/sql` とドライバー(pgx)を `import` できるのは、`sqldb` だけです。

[pgstore/sqldb/sqldb.go の statement](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L22-L23)

```go
// statement は、問い合わせの文。名前を公開しないため、口の外からは、文字列の定数だけを渡せる。
type statement string
```

[pgstore/sqldb/sqldb.go の QueryRow](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L90-L93)

```go
// QueryRow は、1行を読む。読むのは、戻り値の Scan を呼んだ時点である。
func (d *DB) QueryRow(ctx context.Context, query statement, args ...any) Row {
	return Row{row: d.db.QueryRowContext(ctx, string(query), args...)}
}
```

`QueryRow` の2番目の引数は、`string` ではなく `statement` です。この小さな違いが、SQL インジェクションを防ぎます。

`statement` は小文字で始まるので、`sqldb` の外では名前を書けません([Go の言語仕様「Exported identifiers」](https://go.dev/ref/spec#Exported_identifiers)。2027-01-01 に確認)。`statement(query)` という変換も書けないことになります。外から渡せるのは、型を付けていない文字列の定数だけです。Go は、そのような定数を、値を表せる型の引数にそのまま渡せます([Go の言語仕様「Assignability」](https://go.dev/ref/spec#Assignability)。2027-01-01 に確認)。

<!-- 引用ではない -->
```go
// 説明のために書いた例です。ca-chat-app のコードではありません。
const byHandle = `SELECT id FROM users WHERE handle = $1`

db.QueryRow(ctx, byHandle, handle)                                       // 通る
db.QueryRow(ctx, "SELECT id FROM users WHERE handle = '"+handle+"'")     // コンパイルできない
db.QueryRow(ctx, fmt.Sprintf("SELECT id FROM users WHERE id = %s", raw)) // コンパイルできない
```

2つ目と3つ目は、変数を混ぜて作った `string` 型の値なので、`statement` の引数には渡せません。入力の値を文に混ぜる書き方が、**実行する前に失敗します**。値は `$1` のような印を置き、別の引数で渡します。

テストでも確かめられそうですが、テストが見つけるのは、値を入れて試した操作だけです。型なら、すべての操作に効きます(ADR-0004「理由」)。

定数どうしをつなぐことはできます。つないだ結果も定数だからです。会話の一覧は、共通の部分を定数にして使い回しています。

[pgstore/pgstore.go の一覧の文](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L110-L115)

```go
	selectFirstListed = listedConversations + `
ORDER BY last_sent_at DESC, id DESC LIMIT $2`

	selectListedAfter = listedConversations + `
WHERE (last_sent_at, id) < ($2, $3)
ORDER BY last_sent_at DESC, id DESC LIMIT $4`
```

### sqldb は、層ではない

`pgstore` と `sqldb` は、合わせて1つのアダプターです。それでも go-arch-lint の設定では別の部品にしています。`database/sql` を使える範囲を、さらに狭めるためです。組み立ての `app` も `cmd/server` も、`sqldb` を `import` できません。

`sqldb` は `outport` も `domain` も知りません。受け取るのは SQL の文と、ばらした値だけです。

## 確定の範囲

ユースケースは、トランザクションを知りません。まとめて確定したい読み書きは、出力ポートの1つの操作になっています([ポートの資料](04-ports.md#操作の形は手順に合わせる))。操作の中で範囲を区切るのが `InTx` です。

[pgstore/sqldb/sqldb.go の InTx](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L128-L145)

```go
// InTx は、fn を、1つのトランザクションの中で呼ぶ。
//
// fn が、エラーを返した場合は、取り消して、そのエラーを、そのまま返す。返さなかった場合は、コミットする。
func (d *DB) InTx(ctx context.Context, fn func(tx *Tx) error) error {
	tx, err := d.db.BeginTx(ctx, nil)
	if err != nil {
		return fmt.Errorf("sqldb: トランザクションを始められなかった: %w", err)
	}
	// コミットの後では、何もしない。fn の中の異常(パニック)でも、取り消す。
	defer func() { _ = tx.Rollback() }()
	if err := fn(&Tx{tx: tx}); err != nil {
		return err
	}
	if err := tx.Commit(); err != nil {
		return fmt.Errorf("sqldb: コミットできなかった: %w", err)
	}
	return nil
}
```

渡した関数がエラーを返せば取り消し、`nil` を返せば確定します。開始と終了を別々に呼ぶ形ではないので、確定や取り消しを書き忘れることがありません(解釈)。

メッセージの保管で使い方を見ます。トランザクションの中だけを抜き出しました。

[pgstore/pgstore.go の Save の前半](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L236-L259)

```go
	err := s.db.InTx(ctx, func(tx *sqldb.Tx) error {
		low, high := string(pair.Low()), string(pair.High())
		if _, err := tx.Exec(ctx, insertConversation, low, high); err != nil {
			return fmt.Errorf("pgstore: 会話を保管できなかった: %w", err)
		}
		var convID string
		found, err := tx.QueryRow(ctx, lockConversation, low, high).Scan(&convID)
		if err != nil {
			return fmt.Errorf("pgstore: 会話を引けなかった: %w", err)
		}
		// …(略)
		var position int64
		var sentAt time.Time
		inserted, err := tx.QueryRow(ctx, insertMessage,
			convID, string(draft.Sender), draft.SendID.String(), draft.Body.String(), draft.SentAt,
		).Scan(&position, &sentAt)
		if err != nil {
			return fmt.Errorf("pgstore: メッセージを保管できなかった: %w", err)
		}
		if !inserted {
			return errDuplicateSend
		}
```

1. 会話を入れる。すでにあれば、何もしない。
2. 会話の行をロックして読む。同じ会話への別の保管は、ここで待つ。
3. メッセージを入れる。順序は、その会話の最大に1を足す。
4. 同じ送信がすでにあれば、`errDuplicateSend` を返す。

[Save の約束](04-ports.md#操作の約束)の「順序は重複しない」「同じ2人の会話は1つ」「送り直しは新たに保管しない」が、この3つの文と、4の取り消しで実現されています。

### 取り消すために、エラーを返す

4の `errDuplicateSend` は、失敗ではありません。送り直しは正常な出来事です。それでもエラーを返すのは、**1で入れた会話を取り消すため**です。同じ送信の識別子を別の相手に使った場合、確定すると、メッセージのない会話が残ります。

トランザクションの外に出たら、正常な結果に戻します。

[pgstore/pgstore.go の Save の後半](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L269-L279)

```go
	if errors.Is(err, errDuplicateSend) {
		first, err := s.findBySend(ctx, draft.Sender, draft.SendID)
		if err != nil {
			return domain.Message{}, false, err
		}
		return first, false, nil
	}
	if err != nil {
		return domain.Message{}, false, err
	}
	return msg, true, nil
```

この形は、ほかの操作でも使います。`errNotRegistered`、`errNotReplaced`、`errContactNotReplaced`、`errNotCreated` は、どれも「取り消すが、失敗ではない」という合図です。アダプターの外へは出ません。

## 書き込む時の3つの確認を、SQL で実現する

[ADR-0014](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0014-conditional-write-placement.md) は、規則の判定をユースケースに置き、保管の操作が確かめてよいことを3つに限りました([ポートの資料](04-ports.md#操作の形は手順に合わせる))。SQL では次のように書きます。

| 確かめること | SQL での書き方 | 例 |
|---|---|---|
| 1. 前提にした対象が、まだある | 削除して、消えた行があるかを見る。または `SELECT 1` で探す | `CompleteRegistration`、`ReplaceContact` |
| 2. 判定に使った内容が、変わっていない | `WHERE` に、判定に使った値を加える | `ChangeSecret`、`ReplaceSession`、`SaveResetApplication` |
| 3. 重複を許さない | 表の `UNIQUE` 制約 | `Save`、`CompleteRegistration`、`UpdateProfile` |

### 1と2: パスワードの変更

ユースケースの側は、[ユースケースの資料](05-usecase.md#判定と書き込みの間に割り込まれたら)で見ました。照合に使った値(`current`)を一緒に渡していました。受け取る側では、`expected` という名前の引数です。

[pgstore/secrets.go の ChangeSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets.go#L153-L172)

```go
		updated, err := tx.Exec(ctx, updateSecret, string(user), expected.String(), replacement.String())
		if err != nil {
			return outport.SecretReplacement{}, fmt.Errorf("pgstore: 秘密を書き換えられなかった: %w", err)
		}
		if updated == 0 {
			return outport.SecretReplacement{Result: outport.SecretStale}, nil
		}
		var one int
		found, err := tx.QueryRow(ctx, selectSessionOfUser, keep.String(), string(user)).Scan(&one)
		if err != nil {
			return outport.SecretReplacement{}, fmt.Errorf("pgstore: 操作した端末のログイン状態を引けなかった: %w", err)
		}
		if !found {
			return outport.SecretReplacement{Result: outport.SecretTargetGone}, nil
		}
		var removed []domain.SessionID
		if err := tx.Query(ctx, collectSessionIDs(&removed), deleteOtherSessionsOfUser, string(user), keep.String()); err != nil {
			return outport.SecretReplacement{}, fmt.Errorf("pgstore: 利用者のログイン状態を除けなかった: %w", err)
		}
		return outport.SecretReplacement{Result: outport.SecretReplaced, Removed: removed}, nil
```

`updateSecret` の文は次の1行です。

[pgstore/secrets.go の updateSecret](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/secrets.go#L57-L58)

```go
	// 同時に、同じ行を書き換えようとしたトランザクションは、先のものが終わるまで待ち、書き換えた後の値で、条件を評価し直す。
	updateSecret = `UPDATE users SET secret = $3 WHERE id = $1 AND secret = $2`
```

`AND secret = $2` が2の確認です。ユースケースが読んだ後に、別の要求がパスワードを変えていれば、この条件に当たる行がなくなります。変わった行の数は0になり、アダプターは `SecretStale` を返します。

続く `selectSessionOfUser` が1の確認です。操作した端末のログイン状態が、まだあるかを見ます。

アダプターは、**渡された値と同じかどうか**しか見ていません。「パスワードが正しいか」は知りません。断るのか、やり直すのかも決めません。種類を返すだけです。

ログインは少し違います。利用者の行を書き換えないので、条件を付けて読み、確定するまでほかの操作に書き換えさせないロック(`FOR SHARE`)を取ります([sessions.go の ReplaceSession](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sessions.go))。ロックを取る順とデッドロックは [トランザクションとロック](../03-server/05-transactions-and-locking.md) で扱います。

### 3: 重複を許さない制約

プロフィールの編集では、新しい識別名が使われていないことを、ユースケースが先に調べます。しかし、調べてから書くまでの間に、別の人が同じ識別名を取るかもしれません。最後に止めるのは、表の制約です。

新しい行を入れる文では、制約に当たったら何もしない書き方を使います(`ON CONFLICT DO NOTHING`。[PostgreSQL の文書「INSERT」](https://www.postgresql.org/docs/19/sql-insert.html)。2027-01-01 に確認)。入った行の数が0なら、重複です。

既にある行を書き換える `UPDATE` では、制約に当たるとエラーになります。このエラーは `sqldb` が見分けます。

[pgstore/sqldb/sqldb.go の ScanUnique](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L55-L66)

```go
// ScanUnique は、制約のある項目を書き換える文が返す行を、Scan と同じく、dest に読む。
//
// 重複を許さない制約に当たった場合は、エラーとせず、conflict を true にする。ドライバのエラーは、当たったキーの値を持つため、
// 返さない(ADR-0004)。トランザクションの中で当たった場合は、続く文が、受け付けられない。取り消す。
func (r Row) ScanUnique(dest ...any) (found, conflict bool, err error) {
	found, err = r.Scan(dest...)
	var violation *pgconn.PgError
	if errors.As(err, &violation) && violation.Code == uniqueViolation {
		return false, true, nil
	}
	return found, false, err
}
```

ドライバーのエラーは、当たった値(メールアドレスや識別名)を持っています。外へ返すと、記録に出る恐れがあります。そこで `conflict` という真偽値に替えます。pgx の型も、PostgreSQL のエラーの番号も、`sqldb` の外へは出ません。

`pgstore` は `conflict` を `outport.ProfileHandleTaken` に替え、ユースケースはそれを `inport.ReasonHandleTaken` に替えます。**境界を1つ越えるたびに、その層の言葉に直しています。**

```mermaid
flowchart LR
  A["23505<br>PostgreSQL"] --> B["conflict<br>sqldb"] --> C["ProfileHandleTaken<br>outport"] --> D["ReasonHandleTaken<br>inport"] --> E["409 handle_taken<br>httpapi"]
```

### 時刻の比較は、消す操作だけ

期限を過ぎたものを消す操作は、SQL に比較を書いています(`DELETE … WHERE expires_at <= $1`)。規則の判定をアダプターに置いているように見えます。

ADR-0014 は、この操作に限って許しました。消すことは整理で、利用者への応答に現れないためです。断る判定は、消したかどうかによらず、使う時にユースケースが行います。時刻も、データベースの `now()` ではなく、ユースケースが渡します。

## 表は、起動時に作る

`pgstore.Open` は、表がなければ作ります。表の定義も、SQL の定数として `pgstore` の中にあります。ほかの層は、表があることを知りません。

表の形を変えても、すでにあるデータには反映されません。`v0.1.0` には、データを保ったまま表を変える道具がなく、ボリュームを作り直します(ADR-0004「帰結」)。

## なぜこうしたか

| 採らなかった案 | 理由 | 出所 |
|---|---|---|
| ORM を使う | 軽量で用途を絞った依存物にする、という開発者の要求に合わない | ADR-0004「検討した代替案」 |
| `sqldb` を置かず、テストとレビューで確かめる | テストのない操作の誤りが通る | 同上 |
| `database/sql` を通さず、pgx を直接使う | 固有の機能がまだ要らない。要ると分かれば、`sqldb` の中だけを変える | 同上 |
| テストでは SQLite を使う | 開発者の判断。時間の利得を確かめられず、2つの保管先で動く文を保つ負担がある | 同上 |
| パスワードの置き換えと、ログイン状態の削除を、ポートごとに別の操作にする | 途中で止まると、パスワードだけが変わり、以前のログインが残る | ADR-0014「検討した代替案」 |
| 期限の判定を、SQL に書く | 規則が、ドメインと SQL の2か所になる | 同上 |

## つまずきやすい点

- **`found` が `false` でも、`Scan` は失敗していない。** 標準の `database/sql` は、行がないと `sql.ErrNoRows` を返します。`sqldb` がそれを `found` に直しています。
- **`InTx` の中で、`s.db` を使わない。** 引数の `tx` を使います。`s.db` で発行した文は、別の接続で動き、トランザクションに入りません。`sql.DB` は、接続を束ねたものだからです([database/sql「DB」](https://pkg.go.dev/database/sql#DB)。2027-01-01 に確認)。
- **`Save` の重複のときだけ、`InTx` の外で `s.findBySend` を呼ぶ。** 書き間違いではありません。先のトランザクションを取り消した後に、最初に保管されたメッセージを読んでいます。
- **結果の種類とともに `nil` を返す。** `CompleteRegistration` は、利用者を作らなかったときも `error` は `nil` です。呼ぶ側は種類を必ず見ます。
- **約束は、ここには書いていない。** コメントに「約束は、outport.Accounts にある」とあります。守るべきことは [outport.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/outport/outport.go) を読みます。

## 確認問題

**問1.** `selectApplication` の文に `AND expires_at > now()` を足せば、ユースケースの期限の判定を省けそうです。何が問題ですか。

<details>
<summary>答え</summary>

「期限ちょうどは過ぎたものとする」という規則が、ドメインの `ExpiredAt` と SQL の2か所に分かれます。

時刻の基準もデータベースの時計になります。ユースケースが操作の最初に取った時刻と食い違い、テストで時間を進めることもできなくなります。

</details>

**問2.** 一覧の並び順を利用者が選べるようにするため、`selectFirst + " ORDER BY " + column` という文を作りました。`column` は変数です。どうなりますか。どう書けばよいですか。

<details>
<summary>答え</summary>

コンパイルできません。変数をつないだ結果は `string` 型の値で、`statement` の引数に渡せないためです。

並び順ごとに定数の文を用意し、どれを使うかを `if` などで選びます。`History` も、起点があるかどうかで2つの定数を使い分けています。

</details>

**問3.** `replaceSecret` は、結果が `SecretReplaced` でなければ `errNotReplaced` を返して取り消します。これを省いて `nil` を返すと、`ChangeSecret` で何が起こりえますか。

<details>
<summary>答え</summary>

操作した端末のログイン状態がなかった場合(`SecretTargetGone`)に、パスワードだけが変わります。`updateSecret` は、ログイン状態を調べるより先に実行されているためです。

ユースケースは「ログインが必要です」と断るので、利用者には変わったことが伝わりません。「満たさなかった結果では、何も変えない」という約束に反します。

</details>

## 次に読む資料

[そのほかの出力側のアダプター](08-outbound-adapters-others.md)

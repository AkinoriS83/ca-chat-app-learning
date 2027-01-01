# PostgreSQL と pgx

## この資料で分かること

- どんな表があり、制約と索引が何を守り、何を速くしているか
- Go から PostgreSQL へ、文と値がどう渡るか
- 「続きを読む」を、件数ではなく位置で指定する理由
- 保管先のログに、利用者の値を残さないための設定

先に読む資料: [保管のアダプター](../02-clean-architecture/07-outbound-adapter-pgstore.md)

層から見た役割(`Store` が3つのポートを実装すること、`sqldb` を分けた理由、操作の形)は、[保管のアダプター](../02-clean-architecture/07-outbound-adapter-pgstore.md)で説明しました。この資料では、PostgreSQL の側を見ます。トランザクションとロックは、[次の資料](05-transactions-and-locking.md)に分けました。

PostgreSQL の文書への参照は、どれも 19 のもので、2027-01-02 に確かめました。

## 表

```mermaid
erDiagram
  users ||--o{ sessions : "ログイン状態"
  users ||--o| reset_applications : "再設定の申し込み"
  users ||--o| contact_changes : "連絡先の変更の申し込み"
  conversations ||--o{ messages : "メッセージ"
  applications {
    TEXT contact PK
    BYTEA token_hash
    TIMESTAMPTZ expires_at
  }
  users {
    UUID id PK
    TEXT contact UK
    TEXT handle UK
    TEXT display_name
    TEXT secret
  }
  sessions {
    UUID id PK
    BYTEA token_hash
    UUID user_id FK
    TIMESTAMPTZ expires_at
  }
  conversations {
    UUID id PK
    TEXT user_low
    TEXT user_high
  }
  messages {
    UUID conversation_id PK, FK
    BIGINT position PK
    TEXT sender_id
    UUID send_id
    TEXT body
    TIMESTAMPTZ sent_at
  }
```

図では、`reset_applications` と `contact_changes` の項目を省きました。線は、外部キーがあるものだけです。会話とメッセージの表も利用者の識別子を持ちますが、利用者の表を参照していません。いない利用者の値が入っても、保管先は止めません([アーキテクチャ概要](../../../../ca-chat-app/blob/v0.1.0/docs/architecture.md)「境界要素と、決まり」)。

メッセージの表が、いちばん多くのことを語っています。

[pgstore/pgstore.go の createMessages](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L41-L51)

```go
	createMessages = `
CREATE TABLE IF NOT EXISTS messages (
  conversation_id UUID        NOT NULL REFERENCES conversations (id),
  position        BIGINT      NOT NULL,
  sender_id       TEXT        NOT NULL,
  send_id         UUID        NOT NULL,
  body            TEXT        NOT NULL,
  sent_at         TIMESTAMPTZ NOT NULL,
  PRIMARY KEY (conversation_id, position),    -- 順序と、履歴の取得の索引(MSG-07、MSG-15)
  UNIQUE (sender_id, send_id)                 -- 同じ送信を、1つにする(MSG-08)
)`
```

### 型の選び方

| 型 | 使う項目 | 意味 |
|---|---|---|
| `UUID` | 識別子 | 乱数から作った128ビットの値。`gen_random_uuid()` で作る |
| `BIGINT` | `position` | 64ビットの整数。会話ごとに1から始まる |
| `TEXT` | 本文、メールアドレスなど | 長さの上限のない文字列 |
| `BYTEA` | `token_hash` | バイトの列。SHA-256 の32バイトをそのまま入れる |
| `TIMESTAMPTZ` | 日時 | 時差を考えた日時 |

**長さの上限を、表に書いていません。** 本文は2,000文字まで、という規則はドメインにあります。表にも書くと、規則が2か所になります(解釈)。

**`TIMESTAMPTZ` は、時差を保存しません。** 受け取った日時を協定世界時(UTC)に直して持ちます。元の時差は残りません([8.5. Date/Time Types](https://www.postgresql.org/docs/19/datatype-datetime.html))。読み出した後に `.UTC()` を呼んでいるのは、Go の側の表し方をそろえるためです(解釈)。

**日時の細かさが、Go と違います。** PostgreSQL はマイクロ秒まで(同上)、Go の `time.Time` はナノ秒まで持ちます。`insertMessage` が `RETURNING position, sent_at` で日時も受け取り直しているので、送信の応答と、後で読む履歴の日時が食い違いません。

## 制約: 守れないものは、入らない

| 制約 | 守ること | 項目 |
|---|---|---|
| `users.contact` の `UNIQUE` | 1つのメールアドレスに、利用者は1人 | AUTH-11 |
| `users.handle` の `UNIQUE` | 識別名は重複しない | AUTH-17 |
| `conversations (user_low, user_high)` の `UNIQUE` | 同じ2人の会話は1つ | CNV-05 |
| `messages (sender_id, send_id)` の `UNIQUE` | 同じ送信は1通 | MSG-08 |
| `messages (conversation_id, position)` の主キー | 同じ会話に、同じ順序は1つ | MSG-07 |
| `applications.contact` の主キー | 登録の申し込みは、メールアドレスごとに1つ | AUTH-08 |

`conversations` の制約が働くのは、2人をいつも同じ順に並べているからです。アリスからボブでも、ボブからアリスでも、`user_low` と `user_high` は同じ値になります([2人の組](../02-clean-architecture/03-domain.md#2人の組))。並べ替えがなければ、2つの会話ができてしまいます。

こうした約束は、プログラムで「先に調べて、なければ入れる」だけでは守れません。調べてから入れるまでの間に、別の要求が入れるためです。サーバーのメモリでロックする方法は、サーバーが2台になると効きません。**どのサーバーから来た書き込みも必ず通る場所**が保管先なので、そこに置いています([ADR-0004](../../../../ca-chat-app/blob/v0.1.0/docs/adr/0004-message-and-conversation-storage.md)「決定」)。

`token_hash` には `UNIQUE` がありません。256ビットの乱数から作る値なので、重ならないためです。

## 索引: 探し方に合わせて、並べておく

索引は、本の巻末の索引と同じです。表とは別に、値を並べ替えたものを持ち、全部を読まずに目的の行へたどり着けるようにします。主キーと `UNIQUE` には、索引が自動で作られます。同じ索引を自分で作る必要はありません([11.6. Unique Indexes](https://www.postgresql.org/docs/19/indexes-unique.html))。

ca-chat-app が自分で足した索引は6つです。

| 索引 | 速くする操作 |
|---|---|
| `conversations (user_high)` | 会話の一覧 |
| `messages (conversation_id, sent_at)` | 会話ごとの、最後の送信の日時 |
| `applications (token_hash)`、`reset_applications (token_hash)`、`sessions (token_hash)` | リンクや Cookie の資格から引く |
| `sessions (user_id)` | 利用者のログイン状態を、まとめて消す |

### 項目の順に、意味がある

2つの項目の索引は、1つ目で並べ、同じものの中を2つ目で並べます。名字、名前の順に並んだ名簿と同じです。名字だけでも探せますが、名前だけで探すのは苦手です。最も効くのは、左の項目に条件があるときです([11.3. Multicolumn Indexes](https://www.postgresql.org/docs/19/indexes-multicolumn.html))。

会話の一覧は、自分が `user_low` の会話と `user_high` の会話の両方を探します。`UNIQUE (user_low, user_high)` の索引は、左の `user_low` には効きます。`user_high` のために、もう1つ索引を足しています。

### 実際に使われているか

`EXPLAIN` を付けると、PostgreSQL がどう探すかを見られます。

会話2,001件、メッセージ22万件を入れた `postgres:19.0-bookworm` で、一覧の文を調べました(2027-01-02)。利用者の会話は10件です。

```text
Limit
  ->  Sort
        Sort Key: … DESC, c.id DESC
        ->  Bitmap Heap Scan on conversations c
              ->  BitmapOr
                    ->  Bitmap Index Scan on conversations_user_low_user_high_key
                    ->  Bitmap Index Scan on conversations_user_high
              SubPlan
                ->  … Index Only Scan Backward using messages_conversation_id_sent_at (loops=10)
```

2つの索引で自分の会話を集め、会話ごとに1回ずつ、最も新しい日時だけを索引の端から読んでいます。22万件のメッセージは読んでいません。

一覧の文は、こうなっています。

[pgstore/pgstore.go の listedConversations](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L101-L108)

```go
	// 利用者が参加者である会話と、その最後の送信の日時。最大は、会話ごとに、副問い合わせで引く。
	// 結合して、集約する書き方では、メッセージの表の、全件を読む。
	listedConversations = `
SELECT id, user_low, user_high, last_sent_at FROM (
  SELECT c.id, c.user_low, c.user_high,
    (SELECT MAX(m.sent_at) FROM messages m WHERE m.conversation_id = c.id) AS last_sent_at
  FROM conversations c WHERE c.user_low = $1 OR c.user_high = $1
) AS listed`
```

`MAX` を、会話ごとの副問い合わせで求めているのがこつです。コメントにあるとおり、2つの表を結合してから会話ごとにまとめる書き方では、メッセージをすべて読んでいました。

代わりに、**手間は自分の会話の数に比例します**。50件だけ示す場合でも、並べるためには、すべての会話の日時が要るからです。最後の日時を会話の表に持たせれば軽くなりますが、送信のたびに書き換えることになります。今の規模では支障がないと見て、見送っています(ADR-0004「帰結」)。

行が少ない表では、索引があっても使われません。全部読んだほうが早いと判断されるためです。開発用の少ないデータで `EXPLAIN` を見ても、本当の動きは分かりません。

## 続きの位置: OFFSET を使わない

履歴は、新しいほうから50件ずつ読みます。続きの指定のしかたは、2つ考えられます。

| | 件数で指定する | 位置で指定する |
|---|---|---|
| 要求 | 「10,000件飛ばして、50件」 | 「順序10,000より古いものを、50件」 |
| SQL | `OFFSET 10000 LIMIT 51` | `position < 10000 … LIMIT 51` |
| 読んだブロック | 431 | 9 |
| 途中で新しいメッセージが増えると | ずれて、同じものが2度出る | ずれない |

ブロックの数は、2万件の会話で、履歴の文を `EXPLAIN (ANALYZE, BUFFERS)` で調べたものです(2027-01-02)。飛ばす行も、サーバーの中では計算しなければなりません([7.6. LIMIT and OFFSET](https://www.postgresql.org/docs/19/queries-limit.html))。

ca-chat-app は、位置で指定します。

[pgstore/pgstore.go の履歴の文](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L91-L99)

```go
	selectLatestMessages = `
SELECT position, sender_id, body, sent_at FROM messages
WHERE conversation_id = $1
ORDER BY position DESC LIMIT $2`

	selectMessagesBefore = `
SELECT position, sender_id, body, sent_at FROM messages
WHERE conversation_id = $1 AND position < $2
ORDER BY position DESC LIMIT $3`
```

主キーの索引が `(conversation_id, position)` の順なので、会話を決め、そこから後ろへ51件たどるだけで済みます。

### 1件多く読む

`limit` は50ですが、SQL には51を渡しています。51件返れば「まだ古いものがある」と分かり、1件を捨てます。件数を数える問い合わせを、別に送らずに済みます。

[pgstore/pgstore.go の History の終わり](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L335-L341)

```go
	more := len(msgs) > limit
	if more {
		msgs = msgs[:limit]
	}
	// 新しい側から引いたものを、順序の昇順に並べ直す。
	slices.Reverse(msgs)
	return msgs, more, true, nil
```

### 位置が、2つの項目で決まるとき

会話の一覧は、最後の送信の日時で並びます。日時は重なることがあるので、日時だけを位置にすると、同じ日時の会話を飛ばすか、2度出すかしてしまいます。そこで、識別子と組にします。

[pgstore/pgstore.go の一覧の続き](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/pgstore.go#L113-L115)

```go
	selectListedAfter = listedConversations + `
WHERE (last_sent_at, id) < ($2, $3)
ORDER BY last_sent_at DESC, id DESC LIMIT $4`
```

`(a, b) < (c, d)` は、左の項目から順に比べます。日時が小さければ当たり、同じなら識別子を比べます([9.26.5. Row Constructor Comparison](https://www.postgresql.org/docs/19/functions-comparisons.html#ROW-WISE-COMPARISON))。`a < c AND b < d` と書くと、意味が変わります。

並べる順(`ORDER BY`)と比べる順は、必ずそろえます。

クライアントに渡す続きの位置は、`<マイクロ秒>_<会話の識別子>` という文字列です([domain/list_position.go](../../../../ca-chat-app/blob/v0.1.0/server/internal/domain/list_position.go))。マイクロ秒にしているので、PostgreSQL が持つ細かさと一致します。ミリ秒に丸めると、境目の会話が抜けるか、重なります(解釈)。

この値は、ほかの人の会話を見る手掛かりにはなりません。どんな値を入れても、結果は `c.user_low = $1 OR c.user_high = $1` で自分の会話に絞られます。

## Go から、文を送る

### database/sql と pgx

`database/sql` は、データベースを問わない標準ライブラリの入り口です。PostgreSQL との実際のやり取りは、ドライバーの pgx が受け持ちます。

[pgstore/sqldb/sqldb.go の Open](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L72-L85)

```go
func Open(ctx context.Context, url, password string) (*DB, error) {
	cfg, err := pgx.ParseConfig(url)
	if err != nil {
		// ドライバのエラーは、接続の指定の内容を含みうるため、包まない。
		return nil, errors.New("sqldb: 接続の指定を、読めなかった")
	}
	cfg.Password = password
	db := stdlib.OpenDB(*cfg)
	if err := db.PingContext(ctx); err != nil {
		_ = db.Close()
		return nil, fmt.Errorf("sqldb: 保管先に、接続できなかった: %w", err)
	}
	return &DB{db: db}, nil
}
```

`*sql.DB` は、1本の接続ではなく、**接続を束ねたもの**です。必要に応じて増やし、使い終わったら取っておきます。複数の goroutine から同時に使えます([database/sql「DB」](https://pkg.go.dev/database/sql#DB)。2027-01-02 に確認)。そのため、起動時に1つ作って、ずっと使います。

`stdlib.OpenDB` は、まだ接続しません。`PingContext` で実際につないでみて、だめなら起動を止めます。

同時に開く接続の数に、上限は設定していません。既定は無制限です(同「DB.SetMaxOpenConns」)。

接続の指定(`url`)にパスワードを入れず、別に渡しているのは、指定がエラーの文面に出ることがあるためです。`ParseConfig` のエラーは、包まずに自分の文面に替えています。

### 値は、文と別に届く

`$1`、`$2` は、値が入る場所の印です。値は、文に埋め込まれるのではなく、別に送られます。pgx は既定で、文を先に準備(prepare)させ、値を後から渡し、準備した文を使い回します([pgx「ConnConfig」](https://pkg.go.dev/github.com/jackc/pgx/v5@v5.14.1#ConnConfig)。2027-01-02 に確認)。

PostgreSQL は、値を受け取る前に文の意味を決めています。値に `'; DROP TABLE users; --` と書かれていても、ただの文字列です。これが、SQL インジェクションを防ぐ仕組みです。

ca-chat-app では、文に変数を混ぜる書き方が[コンパイルできません](../02-clean-architecture/07-outbound-adapter-pgstore.md#sql-を発行する口-sqldb)。

### 1行を読む、複数の行を読む

`QueryRow` は、呼んだだけではエラーを返しません。`Scan` を呼んだときに、まとめて分かります(`database/sql`「DB.QueryRowContext」。2027-01-02 に確認)。`Scan` の引数には、読んだ値を入れる変数の場所(`&id`)を、`SELECT` の順に並べます。順を間違えても、型が同じなら気付けません。

複数の行には、閉じ忘れと、エラーの見落としという落とし穴があります。`sqldb` は、両方を1か所で片付けています。

[pgstore/sqldb/sqldb.go の readRows](../../../../ca-chat-app/blob/v0.1.0/server/internal/adapter/pgstore/sqldb/sqldb.go#L104-L117)

```go
// readRows は、行ごとに、each に渡し、閉じてから、戻る。
func readRows(rows *sql.Rows, each func(scan func(dest ...any) error) error) (err error) {
	defer func() {
		if cerr := rows.Close(); cerr != nil && err == nil {
			err = cerr
		}
	}()
	for rows.Next() {
		if err := each(rows.Scan); err != nil {
			return err
		}
	}
	return rows.Err()
}
```

| 標準ライブラリでの注意 | `readRows` での扱い |
|---|---|
| `rows.Close()` を忘れると、接続が戻らない | `defer` で必ず閉じる |
| `rows.Next()` の `false` は、「終わった」と「失敗した」の両方を表す | 最後に `rows.Err()` を返す |

2つ目は見落としやすい点です。確かめないと、途中で切れた結果を、全部そろった結果として扱ってしまいます。

`each` という関数を受け取る形なので、呼ぶ側には `rows` が見えません。使い方を間違える余地がなくなっています。

## 表を作る

表は、起動時に作ります。`CREATE TABLE IF NOT EXISTS` なので、すでにあれば何もしません。ただし、**表の形が合っているかは確かめません**。同じ名前の表があれば、それでよしとします([CREATE TABLE](https://www.postgresql.org/docs/19/sql-createtable.html))。定義を変えたときに、ボリュームを作り直す必要があるのはこのためです。

`createTables` は、最初に `pg_advisory_xact_lock` を呼びます。2つのサーバーが同時に起動して同時に表を作ろうとすると、`IF NOT EXISTS` を付けていても失敗することがあるためです。アドバイザリーロックは、表や行ではなく、**アプリが決めた番号**に対するロックです。番号に意味を与えるのはアプリで、トランザクションが終わると自動で外れます([13.3.5. Advisory Locks](https://www.postgresql.org/docs/19/explicit-locking.html#ADVISORY-LOCKS))。

## 保管先のログに、値を残さない

制約に当たったとき、PostgreSQL は親切に、当たった値を教えてくれます。

```text
ERROR:  duplicate key value violates unique constraint "t_handle_key"
DETAIL:  Key (handle)=(alice) already exists.
```

`DETAIL` の行は、利用者の識別名やメールアドレスになります。出ていく道は2つあり、別々にふさいでいます。

| 道 | ふさぎ方 |
|---|---|
| ドライバーのエラーとして、Go のプログラムへ | `sqldb` の `ScanUnique` が、真偽値に替える |
| PostgreSQL 自身のログへ | `compose.yaml` で `log_error_verbosity=terse` を指定する |

[compose.yaml の db の command](../../../../ca-chat-app/blob/v0.1.0/compose.yaml#L57-L60)

```yaml
      # エラーの詳細を、ログに出さない。重複を許さない制約のエラーの詳細は、当たった値(連絡先、識別名)を含むためである
      # (CMN-04、ADR-0004)。この指定を、外さない。
      - "-c"
      - "log_error_verbosity=terse"
```

`terse` は、ログから `DETAIL`、`HINT`、`QUERY`、`CONTEXT` を除きます([19.8. Error Reporting and Logging](https://www.postgresql.org/docs/19/runtime-config-logging.html))。効くのは**ログだけ**です。指定した PostgreSQL で制約に当ててみると、ログの `DETAIL` は消えましたが、接続している側には届いたままでした(2027-01-02 に、動かして確かめた)。両方をふさぐ必要があるのは、このためです。

失うものもあります。デッドロックの相手が誰だったか、といった手掛かりもログに出なくなります(ADR-0004「帰結」)。

## なぜこうしたか

ORM、pgx の直接の利用、SQLite を採らなかった理由は[保管のアダプター](../02-clean-architecture/07-outbound-adapter-pgstore.md#なぜこうしたか)にあります。この資料に関わるものを足します。出所は、どれも ADR-0004「検討した代替案」です。

| 採らなかった案 | 理由 |
|---|---|
| 最後の送信の日時を、会話の表に持つ | 保管の約束と表の定義が変わる。同時の送信でも正しく保つ手間がかかる |
| `conversations (user_high)` の索引を足さない | 一覧のたびに、会話の表をすべて読む |
| SQL から、型の付いたコードを生成する | 問い合わせの数が少ない |
| ログに、エラーそのものを出さない | ほかのエラーも、すべて消える |

## つまずきやすい点

- **`SELECT 1 … Scan(&one)` の `one` は使わない。** 行があるかどうかだけを知るための書き方です。
- **`COALESCE($2, handle)` は、「渡されなければ、今の値のまま」。** プロフィールの編集は、変えない項目に `nil` を渡します。`nil` は SQL の `NULL` になり、`COALESCE` が今の値を選びます。
- **削除した行の値も、受け取れる。** `DELETE … RETURNING contact` は、消すことと読むことを1つの文で行います。
- **PostgreSQL のポートは、PC に公開されていない。** 手で SQL を試すには、コンテナの中で `psql` を使います。`docker compose exec db psql -U chat chat` です。

## 次に読む資料

[トランザクションとロック](05-transactions-and-locking.md)

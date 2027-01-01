# ca-chat-app 学習資料

[ca-chat-app](../../../ca-chat-app/tree/v0.1.0) を題材に、Clean Architecture と、それを支える技術を学ぶための資料です。考え方を短く説明し、実際に動くコードで確かめながら進みます。

- **読む人**: 何らかの言語で開発した経験があり、Go と Clean Architecture は学び始めの人
- **対象の版**: ca-chat-app の `v0.1.0`(コミット `98fbd54`)。コードへのリンクも引用も、この版のものです
- **中心**: `02-clean-architecture/`。ほかの分野は、そこから必要に応じて読めます

## 学ぶ順

1. `01-overview/` で、何を作っているか、どう動いているかをつかむ。
2. `02-clean-architecture/` を、番号の順に読む。Go のコードが読みにくければ、先に[このコードを読むための Go](03-server/01-go-language.md)を見る。
3. 残りは、興味のある分野から読む。

ca-chat-app を手元で動かしておくと、理解しやすくなります([動かしてみる](01-overview/01-what-is-ca-chat-app.md#動かしてみる))。

言葉に迷ったら[用語集](glossary.md)を見てください。ca-chat-app は「認証に用いる秘密」(パスワード)のような独自の言い方をします。

## 目次

### 01-overview 全体像

| 資料 | 内容 |
|---|---|
| [ca-chat-app とは](01-overview/01-what-is-ca-chat-app.md) | 目的と仮説、開発の段階、`v0.1.0` で動く機能 |
| [システムの全体像](01-overview/02-system-overview.md) | 実行時の構成、リポジトリの配置、技術の一覧 |

### 02-clean-architecture Clean Architecture

| 資料 | 内容 |
|---|---|
| [Clean Architecture の考え方](02-clean-architecture/01-concepts.md) | 関心の分離、依存規則、依存性逆転、飛ばし禁止 |
| [層とパッケージ](02-clean-architecture/02-layers-and-packages.md) | 7つの層、`import` してよい相手、呼び出しの向きと依存の向き |
| [ドメイン](02-clean-architecture/03-domain.md) | 値の型と検証、再現、2人の組、期限 |
| [入力ポートと出力ポート](02-clean-architecture/04-ports.md) | 18の操作の口、境界のデータ構造、拒否と失敗、操作の約束 |
| [ユースケース](02-clean-architecture/05-usecase.md) | 手順の共通形、時計と乱数、割り込みの扱い、18のユースケースの一覧 |
| [入力側のアダプター](02-clean-architecture/06-inbound-adapters.md) | ハンドラーの形、判定してよい範囲、詰め替え、時間で動く部品 |
| [保管のアダプター: pgstore](02-clean-architecture/07-outbound-adapter-pgstore.md) | 1つの型と3つのポート、SQL を発行する口、確定の範囲、3つの確認 |
| [そのほかの出力側のアダプター](02-clean-architecture/08-outbound-adapters-others.md) | 配信、計数、パスワードの計算、メール、記録。差し替えで変わる範囲 |
| [組み立て](02-clean-architecture/09-composition-root.md) | 手で書く依存の注入、起動点との分担、起動と停止の順 |
| [要求を追って、全層を通して読む](02-clean-architecture/10-follow-a-request.md) | メッセージの送信と配信、パスワードの変更から接続の終了まで |
| [構造を検査で守る](02-clean-architecture/11-enforcing-structure.md) | go-arch-lint と depguard、検査が止めない抜け道、レビューで見る場所 |
| [層ごとのテスト](02-clean-architecture/12-testing-by-layer.md) | 何を偽の実装に替えるか、`apptest` の役割、誤りを見つけるテスト |
| [得たものと、払ったもの](02-clean-architecture/13-tradeoffs.md) | 詰め替えの手間、委譲だけのユースケース、見直す時点、観察記録から読めること |
| [変更の練習](02-clean-architecture/14-exercises.md) | 触る層を予想してから確かめる、6つの練習 |

### 03-server サーバーの技術

| 資料 | 内容 |
|---|---|
| [このコードを読むための Go](03-server/01-go-language.md) | パッケージ、型、エラー、`context`、goroutine とチャネル |
| [HTTP の API](03-server/02-http-api.md) | 経路の振り分け、JSON の読み取り、応答の形、配布物と `Cache-Control` |
| [WebSocket による配信](03-server/03-websocket.md) | ハンドシェイク、接続を扱う goroutine、待ち行列、閉じる符号 |
| [PostgreSQL と pgx](03-server/04-postgresql-and-pgx.md) | 表、制約、索引、続きの位置、Go から文を送る道 |
| [トランザクションとロック](03-server/05-transactions-and-locking.md) | 割り込みに気付く条件、`FOR UPDATE` と `FOR SHARE`、デッドロック、送り直し |
| [メールとログ](03-server/06-mail-and-logging.md) | SMTP のやり取り、メールの形、Mailpit、ログに残すものと残さないもの |

### 04-security セキュリティ

| 資料 | 内容 |
|---|---|
| [パスワードの保管](04-security/01-password-storage.md) | Argon2id の条件、ソルト、保管する文字列、受け付ける長さ |
| [ログイン状態と Cookie](04-security/02-session-and-cookie.md) | 資格の作り方と保管、Cookie の属性、無効にする方法 |
| [別のサイトからの要求への防御](04-security/03-cross-origin-defense.md) | CSRF、DNS rebinding、`Host`・`Sec-Fetch-Site`・固定のヘッダー |
| [メールのリンクと一時的な資格](04-security/04-tokens-and-links.md) | URL の断片、期限と1度きり、再設定とメールアドレスの変更 |
| [頻度の上限と、情報の漏れ](04-security/05-rate-limit-and-information-leak.md) | 2種類の数え方、区別できない応答、応答の時間、XSS |

### 05-client クライアント

| 資料 | 内容 |
|---|---|
| [Svelte、TypeScript、Vite](05-client/01-svelte-typescript-vite.md) | 部品の読み方、型の設定、ビルドが確かめないこと |
| [クライアントの分け方](05-client/02-client-structure.md) | 4つの部分、層を重ねない理由、`import` の向きの検査、画面の選び方 |
| [状態と、即時の反映](05-client/03-state-and-realtime.md) | 要求の結果の扱い、遅れて届いた結果、配信と履歴の突き合わせ、送り直し |
| [多言語対応](05-client/04-i18n.md) | 表示言語の決め方、欠けた文言の検出、`localStorage`、日時の表記 |

### 06-quality-and-tools 品質と道具

| 資料 | 内容 |
|---|---|
| [テストの道具](06-quality-and-tools/01-test-tools.md) | `go test` と `-race`、Vitest の時計、Playwright の探し方と待ち方 |
| [静的な検査](06-quality-and-tools/02-static-analysis.md) | golangci-lint、ESLint、gitleaks、配布物の検査、ロックファイル。見つけるものと見逃すもの |
| [Docker と Compose](06-quality-and-tools/03-docker-and-compose.md) | 段を分けたビルド、`scratch`、profiles、healthcheck、secrets、ポートの公開 |
| [Make と GitHub Actions](06-quality-and-tools/04-make-and-ci.md) | `make check` の9つのターゲット、失敗を忘れない書き方、プルリクエストでの検査 |
| [API のドキュメントを作る道具](06-quality-and-tools/05-api-doc-generator.md) | `go/ast` と `go/types` でコードを読み、拒否の一覧までたどる |

### 07-development-process 開発の進め方

| 資料 | 内容 |
|---|---|
| [文書と、機能の切り分け](07-development-process/01-documents-and-slices.md) | 文書ごとの問い、IDでたどる方法、スライス、捨てる文書と残す文書、ADR |
| [AI との開発](07-development-process/02-working-with-ai.md) | 指示の3つの置き場所、開発者が決めること、作成とレビューの分離、承認でつなぐリレー |

## 読み方の約束

**根拠の書き分け。** 説明の根拠は3種類あり、次のように見分けられます。

| 根拠 | 見分け方 |
|---|---|
| 一般論 | 記事や公式の文書へのリンクと、確かめた日がある |
| ca-chat-app の決定 | ADR、仕様、仮説などの文書へのリンクがある |
| この資料の著者の解釈 | 文の終わりに「(解釈)」とある |

**コードの引用。** 引用の直前に、元の行へのリンクがあります。引用は原文のままで、省いた箇所には `…(略)` と書きます。コードのコメントは読点が多めですが、これも原文のままです。

**項目のID。** コードのコメントには `AUTH-03` や `MSG-07` のようなIDが出てきます。[仕様](../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の項目を指し、「なぜこの処理があるか」をたどれます。

**リンク。** ca-chat-app へのリンクは、GitHub の上で開くことを前提にした相対リンクです。VS Code などの手元のプレビューでは開けません。

## 資料を直すとき

リンクと引用は、スクリプトで検査します。ca-chat-app を隣のディレクトリに置いて実行します。Python 3 の標準ライブラリだけで動きます。

```text
python3 scripts/check-links.py
```

ca-chat-app が別の場所にある場合は、`--app <場所>` を付けます。

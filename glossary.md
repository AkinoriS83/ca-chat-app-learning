# 用語集

ca-chat-app の文書とコードで使う言葉を、一般の呼び方と対応させます。資料の中では、ca-chat-app の呼び方を使います。

各資料を書くときに、語を加えていきます。今あるのは、`01-overview/`、`02-clean-architecture/`、`03-server/`、`04-security/`、`05-client/`、`06-quality-and-tools/` に出てくる語です。

## Clean Architecture の用語

| 用語 | 一般の呼び方 | 意味 | 詳しい資料 |
|---|---|---|---|
| 依存 | dependency | ソースコードの中で、相手の名前を書くこと。Go では `import` に現れる | [考え方](02-clean-architecture/01-concepts.md#依存はimport-で見分けられる) |
| 依存規則 | The Dependency Rule | ソースコードの依存を、内側にだけ向ける規則 | [考え方](02-clean-architecture/01-concepts.md#依存規則) |
| 依存性逆転 | Dependency Inversion | 内側がインターフェイスを定義し、外側が実装することで、呼び出しと逆向きの依存を作ること | [考え方](02-clean-architecture/01-concepts.md#依存性逆転) |
| 飛ばし禁止 | (ca-chat-app の規則) | アダプターが、ユースケースを通らずに、ほかのアダプターへ到達することの禁止 | [考え方](02-clean-architecture/01-concepts.md#ca-chat-app-が加えた規則-飛ばし禁止) |
| ビジネスルール | policy、business rules | ドメイン、ユースケース、ポートをまとめた呼び方 | [考え方](02-clean-architecture/01-concepts.md#ca-chat-app-が加えた規則-飛ばし禁止) |

## 層と部品

| 用語 | 一般の呼び方 | 意味 | 置き場所 |
|---|---|---|---|
| ドメイン | Entities | 利用者、会話、メッセージと、それらが常に満たす規則 | `domain` |
| ユースケース | Use Case、Interactor | 操作ごとの手順 | `usecase` |
| 入力ポート | Input Port | 外側がユースケースを呼ぶためのインターフェイスと、受け渡すデータ構造 | `inport` |
| 出力ポート | 保管については Repository や Gateway のインターフェイス | ユースケースが外側に求めるインターフェイス | `outport` |
| アダプター(入力側) | Controller など | 入力ポートを呼ぶ部品 | `httpapi`、`schedule` |
| ハンドラー | Controller | 入力側のアダプターのうち、HTTP の要求を受けるもの | `httpapi` |
| アダプター(出力側) | 保管については Repository や Gateway の実装 | 出力ポートを実装する部品 | `pgstore`、`memdelivery` など |
| 組み立て | Composition Root、Main | 部品を作ってつなぎ、起動する場所([説明](02-clean-architecture/09-composition-root.md)) | `app`、`cmd/server` |
| 起動点 | main、エントリーポイント | プログラムが始まる場所。起動時の指定を読み、`app.New` を呼ぶ | `cmd/server` |
| 口 | interface | 呼ぶ側に見せるインターフェイス。「入力ポートの口」「端末へ届ける口」のように使う | — |
| 操作の約束 | contract | 出力ポートのコメントに書いた、実装が守ること([説明](02-clean-architecture/04-ports.md#操作の約束)) | `outport` |
| 拒否 | — | 決まりに従って要求を断ること。`inport.Rejection` で返す([説明](02-clean-architecture/04-ports.md#拒否と失敗を分ける)) | `inport`、`usecase` |
| 失敗 | — | 処理を終えられなかったこと。`Rejection` 以外のすべてのエラー | 各層 |
| 検証を通った値 | Value Object に近い | 作る時に規則を確かめた型の値([説明](02-clean-architecture/03-domain.md#検証を通った値だけを型にする)) | `domain` の `Body` など |
| 切り離した処理 | バックグラウンド処理 | 応答の後も続ける処理。メールの送信に使う([説明](02-clean-architecture/05-usecase.md#応答の後も続ける処理)) | `usecase` の `Detached` |
| 詰め替え | mapping | 同じ内容を、境界ごとの別の型に写すこと([説明](02-clean-architecture/06-inbound-adapters.md#詰め替えは2回ある)) | `httpapi`、`usecase` |
| 確定、取り消し | コミット、ロールバック | トランザクションの書き込みを残すこと、なかったことにすること([説明](02-clean-architecture/07-outbound-adapter-pgstore.md#確定の範囲)) | `pgstore` |
| 排他 | ロック | ほかの処理を待たせて、割り込みを防ぐこと。コードのコメントで使う。この資料では「ロック」 | `pgstore`、`memdelivery`、`memlimit` |
| 待ち行列 | queue | 端末へ書き込む前に、届ける内容を溜めておく場所([説明](02-clean-architecture/06-inbound-adapters.md#口は待たせない)) | `httpapi` の `streamSink` |
| 偽の実装 | fake、stub | テストで、インターフェイスの向こう側の代わりに使う実装。ライブラリを使わずに手で書く([説明](02-clean-architecture/12-testing-by-layer.md)) | 各層の `fakes_test.go` など |
| 通しのテスト | 統合テスト | ハンドラーから保管までを、本物どうしでつないで動かすテスト([説明](02-clean-architecture/12-testing-by-layer.md#apptest-全部つないで動かす)) | `apptest` |
| 構造の検査 | アーキテクチャのテスト | 層の決まりへの違反を、道具で見つけること([説明](02-clean-architecture/11-enforcing-structure.md)) | `server/.go-arch-lint.yml`、`server/.golangci.yml` |
| 組(2人の組) | — | 1on1会話の2人。渡す順によらず同じ値になる | `domain` の `Pair` |
| 再現 | reconstitution、restore | 保管した値からドメインの値を作り直すこと。検証をやり直さない([説明](02-clean-architecture/03-domain.md#再現-保管した値を検証せずに戻す)) | `domain` の `Restore…` |

## サーバーの技術の用語

| 用語 | 一般の呼び方 | 意味 | 詳しい資料 |
|---|---|---|---|
| ゼロ値 | zero value | Go の変数が、初期化しなくても持つ値。数は `0`、ポインターは `nil` | [Go](03-server/01-go-language.md#ゼロ値) |
| goroutine | 軽量スレッドに近い | Go で、並行に動く処理の流れ | [Go](03-server/01-go-language.md#goroutine) |
| データ競合 | data race | 複数の goroutine が、順序を付けずに同じ変数へ触れる誤り | [Go](03-server/01-go-language.md#共有するものはロックで守る) |
| 経路 | ルート(route) | メソッドとパスの組。どのハンドラーが受けるかを決める | [HTTP の API](03-server/02-http-api.md#経路) |
| 符号 | エラーコード | 応答の `error` に入れる、拒否と失敗の種類。WebSocket では、接続を閉じる理由の番号 | [HTTP の API](03-server/02-http-api.md#応答を書く)、[WebSocket](03-server/03-websocket.md#閉じる符号) |
| ハンドシェイク | opening handshake | HTTP の要求から、WebSocket の接続に切り替える手続き | [WebSocket](03-server/03-websocket.md#接続を始める-ハンドシェイク) |
| 続きの位置 | カーソル、キーセット方式 | 一覧の続きを、件数ではなく、最後に読んだものの値で示すもの | [PostgreSQL](03-server/04-postgresql-and-pgx.md#続きの位置-offset-を使わない) |
| 分離レベル | isolation level | 同時に動くトランザクションの書き込みが、互いにどう見えるかの決まり | [トランザクション](03-server/05-transactions-and-locking.md#read-committed-文ごとに確定したものを見る) |
| 行ロック | row-level lock | 1つの行に取るロック。`FOR UPDATE`、`FOR SHARE` など | [トランザクション](03-server/05-transactions-and-locking.md#順番に通す-for-update) |
| デッドロック | deadlock | 互いに相手のロックを待ち、どちらも進めなくなること | [トランザクション](03-server/05-transactions-and-locking.md#デッドロック-取る順をそろえる) |
| 受け口 | メールサーバー | 送ったメールを受け取る相手。開発環境では Mailpit | [メールとログ](03-server/06-mail-and-logging.md#誰に送るのか-mailpit) |
| 記録 | ログ | サーバーが出力する出来事の行 | [メールとログ](03-server/06-mail-and-logging.md#ログ) |

## セキュリティの用語

| 用語 | 一般の呼び方 | 意味 | 詳しい資料 |
|---|---|---|---|
| 計算した値 | ハッシュ値 | 元の値から決まり、元の値へは戻せない値。パスワードは Argon2id、資格は SHA-256 で計算する | [パスワードの保管](04-security/01-password-storage.md#何から守るのか) |
| ソルト | salt | 計算のたびに混ぜる乱数。同じパスワードでも違う値になる。秘密ではない | [パスワードの保管](04-security/01-password-storage.md#ソルト-同じパスワードでも違う値にする) |
| 総当たり | brute force | 候補を次々に試して、秘密を当てようとすること | [頻度の上限](04-security/05-rate-limit-and-information-leak.md#パスワードの総当たりを止める) |
| ログイン状態 | セッション | ログインした人を、以後の要求でも見分けるための記録。サーバーが保管する | [ログイン状態](04-security/02-session-and-cookie.md#要求は毎回はじめまして) |
| セッション固定 | session fixation | 攻撃者の知っている資格を使わせ、ログインの後に乗っ取る攻撃 | [ログイン状態](04-security/02-session-and-cookie.md#ログインのたびに新しい資格にする) |
| サイト | site | スキームと、登録できるドメインの組。出所より広く、ポートとサブドメインを見ない | [別のサイトからの要求](04-security/03-cross-origin-defense.md#出所とサイト) |
| CSRF | クロスサイトリクエストフォージェリ | ほかのサイトの画面が、利用者のブラウザから、知らないうちに要求を送らせる攻撃 | [別のサイトからの要求](04-security/03-cross-origin-defense.md#何が起こりうるか) |
| DNS rebinding | — | 名前の行き先を後から変え、別のサーバーへの要求を、同じ出所に見せる攻撃 | [別のサイトからの要求](04-security/03-cross-origin-defense.md#1-宛てた名前を確かめる) |
| 固定のヘッダー | カスタムヘッダー | クライアントが全部の要求に付ける `X-Chat-Client`。別の出所の画面は付けられない | [別のサイトからの要求](04-security/03-cross-origin-defense.md#3-固定のヘッダーを求める) |
| プリフライト | preflight request | 別の出所へ特別な要求を送る前に、ブラウザが送ってよいかを尋ねる要求 | [別のサイトからの要求](04-security/03-cross-origin-defense.md#3-固定のヘッダーを求める) |
| 断片 | フラグメント | URL の `#` より後ろ。サーバーへは送られない。メールのリンクの資格を置く | [メールのリンク](04-security/04-tokens-and-links.md#資格を断片に置く) |
| XSS | クロスサイトスクリプティング | 利用者の入力などを、画面の中でプログラムとして動かす攻撃 | [情報の漏れ](04-security/05-rate-limit-and-information-leak.md#入力をプログラムにしない) |

## クライアントの用語

| 用語 | 一般の呼び方 | 意味 | 詳しい資料 |
|---|---|---|---|
| 表示 | view | 画面の部品と文言。`client/src/ui/` | [クライアントの分け方](05-client/02-client-structure.md#4つの部分) |
| 状態と手順 | — | 何を示しているかと、操作されたら何をするか。`client/src/state/` | [クライアントの分け方](05-client/02-client-structure.md#4つの部分) |
| 部品 | component | 画面の一部を作る `.svelte` のファイル | [Svelte](05-client/01-svelte-typescript-vite.md#svelte-の部品を読む) |
| rune | — | `$state`、`$derived` など、`$` で始まる Svelte の文法 | [Svelte](05-client/01-svelte-typescript-vite.md#rune-という特別な語) |
| 判別できる共用体 | discriminated union | 種類を示す項目(`kind`)で、どの形かを見分ける型 | [TypeScript](05-client/01-svelte-typescript-vite.md#印で見分ける型) |
| 配布物 | build output、bundle | ビルドが作る、ブラウザに配るファイル | [Vite](05-client/01-svelte-typescript-vite.md#vite-が作るもの) |
| 世代 | generation | 画面や会話を替えるたびに進む番号。遅れて届いた結果を見分ける | [状態](05-client/03-state-and-realtime.md#遅れて届いた結果を捨てる) |
| 復元された画面 | bfcache からの復元 | 離れたページを、ブラウザがメモリから元の状態で戻したもの | [クライアントの分け方](05-client/02-client-structure.md#ブラウザの出来事を受ける) |
| 表示言語 | locale に近い | 画面の文言と日時の表記に使う言語。日本語か英語 | [多言語対応](05-client/04-i18n.md#表示言語を決める) |
| 保存領域 | `localStorage` | ブラウザが出所ごとに値を保つ場所。表示言語だけを置く | [多言語対応](05-client/04-i18n.md#選んだ言語を覚える) |

## 品質と道具の用語

| 用語 | 一般の呼び方 | 意味 | 詳しい資料 |
|---|---|---|---|
| 1つの手順 | — | `make check`。検査とテストのすべてを、決まった順に行う | [Make](06-quality-and-tools/04-make-and-ci.md#9つのターゲット) |
| ターゲット | target | `make` に頼める仕事の単位。`secrets`、`e2e` など | [Make](06-quality-and-tools/04-make-and-ci.md#makefile-を読む) |
| 静的な検査 | 静的解析、lint | プログラムを動かさずに、コードを読んで誤りを見つけること | [静的な検査](06-quality-and-tools/02-static-analysis.md#動かさずに見つける) |
| 構文木 | AST | コードを、入れ子の形に直したもの。検査の道具や `make api-doc` が読む | [API のドキュメント](06-quality-and-tools/05-api-doc-generator.md#コードを読む2つの段階) |
| ロックファイル | lock file | 入れる依存物の版と、中身のハッシュ値の一覧 | [静的な検査](06-quality-and-tools/02-static-analysis.md#ロックファイル-同じものを入れる) |
| E2E テスト | end-to-end test | ブラウザを操作して、画面からデータベースまでを通すテスト | [テストの道具](06-quality-and-tools/01-test-tools.md#playwright-ブラウザを操作する) |
| ブラウザコンテキスト | browser context | 1つのブラウザの中の、Cookie などを共有しない独立した場所 | [テストの道具](06-quality-and-tools/01-test-tools.md#2人の利用者を2つのコンテキストで) |
| 段 | stage | `Dockerfile` の `FROM` で始まる区切り。必要なものだけを次の段へ写す | [Docker](06-quality-and-tools/03-docker-and-compose.md#dockerfile-段を分けて作る) |
| サービス | service | `compose.yaml` に書く、コンテナ1種類の設定 | [Compose](06-quality-and-tools/03-docker-and-compose.md#composeyaml-起動用と検査用) |
| ボリューム | volume | コンテナを消しても残る、データの置き場所 | [Compose](06-quality-and-tools/03-docker-and-compose.md#データを残すか捨てるか) |
| CI | 継続的インテグレーション | 変更のたびに、決まった検査を自動で行うこと。ここでは GitHub Actions | [GitHub Actions](06-quality-and-tools/04-make-and-ci.md#プルリクエストで動かす) |
| ランナー | runner | GitHub Actions の命令を実行する機械 | [GitHub Actions](06-quality-and-tools/04-make-and-ci.md#プルリクエストで動かす) |
| 必須の確認 | required status check | 成功するまでマージできない、と GitHub で指定した確認 | [GitHub Actions](06-quality-and-tools/04-make-and-ci.md#マージを止めるのはgithub-の設定) |

## アプリの用語

定義は、ca-chat-app の[ユースケース記述](../../../ca-chat-app/blob/v0.1.0/docs/use-cases.md)「用語」にあります。

| 用語 | ふつうの言い方 |
|---|---|
| 利用者 | 登録を済ませ、ログインしている人 |
| 訪問者 | 登録していない人、またはログインしていない人 |
| 雛形の利用者 | ca-chat-app を使って、自分のサービスを作る開発者 |
| 連絡先 | メールアドレス |
| 識別名 | 重複しないユーザー名。相手を探すときに使う |
| 表示名 | 画面に出る名前。重複してよい |
| 認証に用いる秘密 | パスワード。「秘密」とだけ書くこともある |
| 資格 | トークン。ログイン状態を示すものと、メールのリンクに載せる一時的なものがある |
| 案内 | システムが送るメール |
| 申し込み | 登録、再設定、メールアドレスの変更の途中の状態。メールのリンクを開いて完了する。期限がある |
| 送信元 | 要求を送ってきた相手のアドレス。頻度の上限を数える単位の1つ |
| 頻度の上限 | レート制限。一定の期間に受け付ける回数の上限 |
| 順序 | 会話の中のメッセージの通し番号。コードでは `Position` |
| 送信の識別子 | 送信ごとに端末が決める値。送り直しを見分ける。冪等キーに当たる |
| 端末 | 利用者がアプリを使う単位。1つのブラウザが1つの端末に当たる。ca-chat-app の文書では、ブラウザで動くプログラムや、開発者の PC を指すこともある |
| クライアント | ブラウザで動くプログラム(`client/`)。この資料での呼び方。ca-chat-app の文書では、多くの場合「端末」 |
| 配信 | 保管したメッセージを、開いている画面へすぐに届けること |
| 出所 | オリジン(origin)。スキーム、ホスト、ポートの組 |

## 開発の進め方の用語

| 用語 | 意味 |
|---|---|
| ADR | Architecture Decision Record。設計の判断を1件ずつ残した文書 |
| 仮説 | ca-chat-app が実践している考え。[ca-chat-app とは](01-overview/01-what-is-ca-chat-app.md#試している仮説)で説明 |
| YAGNI | You Aren't Gonna Need It。推測した機能を、先回りして作らないという考え方 |
| ウォーキングスケルトン | 端から端まで動く、最小の形。最初に作る |
| スライス | 機能を、画面から保管先まで縦に切った、開発の単位 |
| 観察記録 | 構造が妨げや助けになった出来事の記録。`O-17` のような番号が付く([説明](02-clean-architecture/13-tradeoffs.md#観察記録25件から読めること)) |
| パススルー | 判定を持たず、出力ポートの1つの操作に任せるだけのユースケース([説明](02-clean-architecture/13-tradeoffs.md#ほとんど何もしないユースケース)) |
| 項目のID | `AUTH-03`、`MSG-07` など。[仕様](../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の項目を指す。CMN は共通、AUTH は利用者と認証、CNV は会話、MSG はメッセージ、LNG は表示言語 |
| 水準のID | `SEC-2`、`PERF-3` など。[企画書](../../../ca-chat-app/blob/v0.1.0/docs/project-plan.md)の非機能要件を指す |

# 用語集

ca-chat-app の文書とコードで使う言葉を、一般の呼び方と対応させます。資料の中では、ca-chat-app の呼び方を使います。

各資料を書くときに、語を加えていきます。今あるのは、`01-overview/` と `02-clean-architecture/` の最初の2つに出てくる語です。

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
| 組み立て | Composition Root、Main | 部品を作ってつなぎ、起動する場所 | `app`、`cmd/server` |
| 口 | interface | 呼ぶ側に見せるインターフェイス。「入力ポートの口」「端末へ届ける口」のように使う | — |
| 操作の約束 | contract | 出力ポートのコメントに書いた、実装が守ること | `outport` |
| 再現 | reconstitution、restore | 保管した値からドメインの値を作り直すこと。検証をやり直さない | `domain` の `Restore…` |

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
| 項目のID | `AUTH-03`、`MSG-07` など。[仕様](../../../ca-chat-app/blob/v0.1.0/docs/spec.md)の項目を指す。CMN は共通、AUTH は利用者と認証、CNV は会話、MSG はメッセージ、LNG は表示言語 |
| 水準のID | `SEC-2`、`PERF-3` など。[企画書](../../../ca-chat-app/blob/v0.1.0/docs/project-plan.md)の非機能要件を指す |

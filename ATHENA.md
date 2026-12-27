# hey-muse / echod を Echo Show 8 第2世代（athena）で動かす

Echo Show 8 第2世代（athena、モデル A8H3N2）に TECHO5 v1.6.88 を導入した実機で、
hey-muse のデーモン **echod** が動作することを確認した記録。
上流 README では Show 8 は "Not tested" 扱いだったもの。

検証環境:

- Echo Show 8 2nd gen（athena / A8H3N2）、導入前の Fire OS は PS75751/7860
- TECHO5 v1.6.88（saiyaku-athena で unlock 済み、スピーカーテーブル B、パネル JD9365+BOE 新版）
- パッチ適用済み echod（arm64）、musepair（arm64）、techo5-pico（arm64）

到達点: BLE ペアリング → Muse 登録 → ウェイクワード検出 → 音声ターンの往復、
日本語 TTS（VOICEVOX 連携）、再起動後も自動で Muse モードに立つ常設化まで動作。

## 1. 音声パッチ（athena.patch）

fork には athena 用のボードプロファイルが無く、既定ビルド（`!dot && !spot`）の
cronos プロファイル（Show 5 第2世代 / crown と共用）がそのまま使われる。
athena の ALSA は card 0 に playback 0 / capture 1（DL1_AWB_Record）/ capture 2（Capture_1）
しか無く、フォーマットも S24_3LE（3バイト詰め）を受け付けない
（S16_LE / S24_LE / S32_LE のみ）。そこで既定プロファイルを athena に合わせて書き換えた。
変更は7ファイル:

| ファイル | 変更 |
|---|---|
| `echod/internal/hardware/mic/device_cronos.go` | `CaptureDevice` 22 → **2**（hw:0,2 = Capture_1） |
| `echod/internal/hardware/speaker/speaker.go` | `PlaybackDevice` 23 → **0**（hw:0,0） |
| `echod/internal/lib/alsa/alsa.go` | `FormatS24_LE = 6` を追加（ALSA の SNDRV_PCM_FORMAT_S24_LE） |
| `echod/internal/hardware/mic/mic.go` | `Bits` 24 → **32**、`Format` を `FormatS24_3LE` → `FormatS24_LE` に。`decode()` と `Mono()` のサンプルストライド 3 → 4バイト |
| `echod/internal/hardware/mic/cancel.go` | `referenceInto()` のストライド 3 → 4バイト |
| `echod/internal/lib/audio/correlate.go` | フレームストライド 3 → 4バイト |
| `echod/internal/lib/audio/stats.go` | `DecodeS24LE3` を4バイト読みに変更（下記） |

athena の S24_LE は「4バイトスロットに LSB 詰めで入り、最上位バイトが符号拡張」
（実測: 小さい符号付き値で上位バイトが 0x00 / 0xff、低いバイトが変化）。
そのため `DecodeS24LE3` はスロットを uint32 LE として4バイト読みする形にした
（旧来の bit23 符号拡張チェックは残してあるが、この形式では実質 no-op）。

注意: チャンネル構成は cronos プロファイルのまま（Mics=2、RefFirst=2）で、
athena の4マイク/4ch ストリームに対して動かしている。ch0（CenterMic）が実マイクなので
ウェイク検出と音声ターンは成立する。AEC の参照チャンネルにはマイク信号が乗る点は未検証。

**上流化への課題**: このパッチは共用プロファイルを直接書き換えるため、
本物の cronos / crown でもデバイス番号とフォーマットが変わってしまう。
正式対応には athena 専用ボードプロファイルへの分離が必要。

## 2. ビルド

echod は独立モジュール（`echod/go.mod`、Go 1.26+ が必要）。上流の手順は armv7 向けだが、
athena は aarch64 なので GOARCH=arm64 でクロスコンパイルする（CGO 不要、無改造で通る）:

```sh
cd echod
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o echod-arm64 ./cmd/echod
GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o musepair-arm64 ./cmd/musepair
```

techo5-pico（内蔵 TTS ヘルパー）は armv7 ビルドしか配布されないため、
zig cc で aarch64 向けに自前ビルドした:

```sh
zig cc -target aarch64-linux-musl -mcpu=cortex_a53 -Os -static \
  -o techo5-pico tools/pico/techo5-pico.c tools/pico/lib/*.c   # ソース配置は tools/pico 配下
```

配置先: `/usr/local/bin/techo5-pico` と音声データ `/usr/share/techo5/pico/`
（rootfs を remount,rw して配置、恒久化済み）。

## 3. BLE ペアリング

athena での最大の未知数だった BLE ペアリングは **無改造で動作**した。
`musepair`（echod/cmd/musepair）を実機で実行すると BlueZ（hci0）経由で
アドバタイズされ、スマートフォンの Muse アプリ（開発者モード → コミュニティデバイス許可）
から接続・Wi-Fi プロビジョニングまで進み、`/data/misc/techo5/muse.json` が発行された。

## 4. コールドブート時の音声クセとラッパー（最重要）

再起動直後の athena では、**誰も** `/dev/snd/pcmC0D2c` を開けない
（echod でも arecord でも、16kHz / 96kHz どちらでも open が EINVAL）。
ところが純正 TECHO5 デーモンが一度 capture を開いた後は、echod でも開けるようになる。
killall でのデーモン再起動では直らない（タイミングではなく「純正が初期化したか」の問題）。

対策として、`/usr/local/bin/techo5` を以下のラッパースクリプトにし、
実体を `/usr/local/bin/echod.real` に退避した。
起動後最初の `run` のときだけ、純正（`/data/misc/techo5/techo5.stock`）を
裏で30秒走らせて初期化させてから echod に exec する:

```sh
#!/bin/sh
# athena: the stock TECHO5 daemon must run briefly after each boot to
# initialize the audio capture path; echod can only open the mic after that.
# First "run" after boot: prime with stock (~30s), then hand over to echod.
if [ "$1" = "run" ] && [ ! -f /tmp/.audio_primed ]; then
  touch /tmp/.audio_primed
  /data/misc/techo5/techo5.stock run >/dev/null 2>&1 &
  sleep 30
  killall techo5.stock 2>/dev/null
  sleep 2
fi
exec /usr/local/bin/echod.real "$@"
```

起動時は毎回、まず TECHO5 の画面が約30秒出てから Muse の時計画面に切り替わるのが正常動作。

## 5. 常設化の手順（概要）

bind mount での仮差し替えから恒久化する際の流れ:

1. マウントスタック（tmpfs + bind）を剥がす。実行中デーモンが掴んでいるため
   通常の umount は Resource busy になる → `umount -l`（lazy）を重ねて剥がし、
   純正 `/usr/local/bin/techo5`（59,310,240 バイト）が見えることを確認。
2. 純正を `/data/misc/techo5/techo5.stock` にバックアップ（ロールバック用）。
3. rootfs を `mount -o remount,rw /` し、echod を別名で置いてから rename で
   `/usr/local/bin/techo5` に差し替え（実行中バイナリへの直接上書き回避）。
   md5 一致を確認して `remount,ro` に戻す。
4. その後、§4 のラッパー + `echod.real` 構成に移行。
5. `state.json` の `update.auto_install` を **false** にする
   （純正の自動アップデートで差し替えが上書きされるのを防ぐ）。

## 6. 日本語音声（VOICEVOX 連携）

内蔵の pico は英語のみで、日本語の回答を読むと片言になる。
echod の音声は OpenAI 形式エンドポイント（`POST {base}/audio/speech`、
`response_format: "pcm"` = 24kHz S16LE mono をストリーム再生）に差し替えられるため、
VOICEVOX エンジンへの変換プロキシ **vv_proxy.py** を挟んだ（`tools/vv-proxy/` に収録）:

- `POST /v1/audio/speech` を受け、VOICEVOX の `/audio_query` → `/synthesis` を呼ぶ
- 返ってきた WAV の data チャンク本体（24kHz S16LE mono）だけを返す
- `voice` の数値文字列を VOICEVOX の speaker 番号として解釈（例: `"2"` = 四国めたん ノーマル）

`state.json` の `brain.muse.speech` に、プロキシの base URL（`http://<NASのLANアドレス>:8787/v1`）、
適当な key（空だと echod がエラーにするため必須）、`voice: "2"` を設定する。
プロキシは NAS 上の Docker（compose、restart unless-stopped）で常時稼働させ、
VOICEVOX エンジン本体（:50021）も同じ LAN 内に置く。

## 7. ウェイクワードについて

同梱の `hey_muse` モデル（合成音声のみで学習）は、所有者の声では
しきい値 0.5 でも発火しなかった。同梱の **"alexa" モデル（しきい値 0.5）** は
即座に反応するため、呼び名は Alexa・中身は Muse という構成で運用している。

## 8. athena で未対応のままの箇所（echod 配下）

Muse モードでは使わないため放置している既知の差異:

- タッチスクリーン: echod が探す入力デバイス名（goodix-ts）が athena と一致せず無効
- ESPHome API: ファクトリ MAC のパス（`/proc/idme/mac_addr`）が Fire OS 側のもので読めない
- バックライト: `/sys/class/leds/lcd-backlight/brightness` が存在しない
- 光センサー: `/sys/class/misc/m_alsps_misc/alsdelay` が存在しない

フレームバッファ表示（800x1280）、物理ボタン（音量/ミュート）、Wi-Fi、SSH は動作する。

## 9. 安全のための注意

- **tee1 / lk / preloader には絶対に書き込まない**（インストーラのロゴ例外を除く）。
  書き込み中の電源・USB 抜きも厳禁。
- TECHO5 インストーラが作る **backups フォルダ（全パーティションのバックアップと
  `home-assistant.key`）は必ず保管**する。Fire OS への完全復帰はここから行う。
- ロールバックは §5 のバックアップ（techo5.stock）を `/usr/local/bin/techo5` に戻すだけ。

## ライセンス

本リポジトリは MIT License（LICENSE 参照）。この athena 対応も同じ条件で公開する。

## 日本語フォント対応（v4）

- 標準の Go フォントには日本語グリフが無く、画面上の日本語がすべて豆腐（□）になっていたのを修正した。
- フォントは **Noto Sans JP**（Regular / Bold）を採用。可変フォントから wght=400 / 700 の静的インスタンスを生成し、`echod/internal/feature/display/fonts/` に同梱して `textfont.go` から `go:embed` で埋め込んだ。ライセンスは SIL OFL 1.1（`fonts/OFL.txt` 同梱）。
- `render.go` / `drawn.go` / `render_styles.go` / `sheet_widgets.go`（spot ビルド側の3ファイル含む）のテキスト描画をすべてこのフォント経由に統一した。MDI アイコンフォントは無変更。
- あわせて折り返しを修正：空白の無い日本語文が1単語扱いで行幅をはみ出していたため、`paint.breakWord` を追加し、実測幅を見ながらルーン境界で分割するようにした。
- 2026-12-27、Echo Show 8（第2世代・athena）実機で日本語が正しく表示されることを確認済み。

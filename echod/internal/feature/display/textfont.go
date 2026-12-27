package display

import (
	_ "embed"
	"log/slog"
	"sync"

	"golang.org/x/image/font/opentype"
)

// The screen's text fonts: Noto Sans JP, embedded because the Show has no font files of its own to
// read. The Go fonts used before carry Latin only, so Japanese words came out as boxes; this one
// carries both. The fonts are Adobe's Noto Sans JP (static instances of the variable font's 400 and
// 700 weights), under the SIL Open Font License 1.1 in fonts/OFL.txt.

//go:embed fonts/NotoSansJP-Regular.ttf
var notoRegularTTF []byte

//go:embed fonts/NotoSansJP-Bold.ttf
var notoBoldTTF []byte

var (
	notoOnce              sync.Once
	notoRegular, notoBold *opentype.Font
)

// notoFonts is the parsed pair, regular and bold, parsed once.
func notoFonts() (regular, bold *opentype.Font) {
	notoOnce.Do(func() {
		var err error
		if notoRegular, err = opentype.Parse(notoRegularTTF); err != nil {
			slog.Error("parsing the regular font failed", "err", err)
		}
		if notoBold, err = opentype.Parse(notoBoldTTF); err != nil {
			slog.Error("parsing the bold font failed", "err", err)
		}
	})
	return notoRegular, notoBold
}

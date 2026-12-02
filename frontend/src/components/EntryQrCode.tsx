"use client";

import QRCode from "qrcode";
import { useEffect, useState } from "react";

type Props = {
  /** QR コードにする URL。 */
  value: string;
  /** 画像の説明。どの入口の QR かを読み上げで区別できるようにする。 */
  label: string;
};

/**
 * 入口の URL の QR コード。
 *
 * ブラウザの中で生成する。入口の URL(展示用はコードも含む)を外部のサービスへ
 * 送らないためである(R11、憲法II)。
 */
export function EntryQrCode({ value, label }: Props) {
  // 画像と、その画像を作った URL を組で持つ。再発行で URL が変わった直後に、新しい画像が
  // できるまで古いコード入りの QR を出し続けると、その間に読み取った人の入力が
  // 入力ミスとして数えられてしまう(R17)。今の URL から作った画像だけを表示する
  const [qr, setQr] = useState<{ value: string; src: string } | null>(null);

  useEffect(() => {
    let cancelled = false;
    QRCode.toDataURL(value, { margin: 2, width: 220, errorCorrectionLevel: "M" })
      .then((src) => {
        if (!cancelled) {
          setQr({ value, src });
        }
      })
      .catch(() => {
        if (!cancelled) {
          setQr(null);
        }
      });
    return () => {
      // 再発行で URL が変わったとき、古い URL の QR を後から表示しない
      cancelled = true;
    };
  }, [value]);

  const src = qr?.value === value ? qr.src : null;
  if (!src) {
    return <p className="admin-muted">QR コードを作成しています…</p>;
  }
  // 画像はブラウザ内で作った data URL なので、next/image の最適化は使えない
  // eslint-disable-next-line @next/next/no-img-element
  return <img className="admin-qr" src={src} alt={label} width={220} height={220} />;
}

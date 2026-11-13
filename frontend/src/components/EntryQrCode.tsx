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
  const [src, setSrc] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    QRCode.toDataURL(value, { margin: 2, width: 220, errorCorrectionLevel: "M" })
      .then((url) => {
        if (!cancelled) {
          setSrc(url);
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSrc(null);
        }
      });
    return () => {
      // 再発行で URL が変わったとき、古い URL の QR を後から表示しない
      cancelled = true;
    };
  }, [value]);

  if (!src) {
    return <p className="admin-muted">QR コードを作成しています…</p>;
  }
  // 画像はブラウザ内で作った data URL なので、next/image の最適化は使えない
  // eslint-disable-next-line @next/next/no-img-element
  return <img className="admin-qr" src={src} alt={label} width={220} height={220} />;
}

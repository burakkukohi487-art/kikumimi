/**
 * 入力の文字数を、backend と同じ数え方で返す。
 *
 * HTML の `maxLength` や `String.length` は UTF-16 の単位で数えるので、「𠮷」や絵文字のような
 * 文字を2つに数え、backend が受け付ける長さの入力をできなくしてしまう。backend の検証
 * (NFC にそろえ、前後の空白を除いて、文字(コードポイント)で数える)と同じにする。
 * 名前、自由記入、要望の短い文、毎日の質問の言葉で使う。
 *
 * @param value 入力された文字列。
 * @returns 文字数。
 */
export function textLength(value: string): number {
  return Array.from(value.normalize("NFC").trim()).length;
}

/**
 * 文字数が上限を超えないよう、末尾を切り詰める。
 *
 * 数え方は `textLength` と同じ。前後の空白は数えないので、上限に収まる最も長い先頭部分を返す。
 *
 * @param value 入力された文字列。
 * @param max 上限の文字数。
 * @returns 上限に収まる文字列。収まっていればそのまま返す。
 */
export function clampText(value: string, max: number): string {
  if (textLength(value) <= max) {
    return value;
  }
  const chars = Array.from(value.normalize("NFC"));
  let end = chars.length;
  while (end > 0 && textLength(chars.slice(0, end).join("")) > max) {
    end -= 1;
  }
  return chars.slice(0, end).join("");
}

/**
 * 名前の文字数を、backend と同じ数え方で返す。
 *
 * @param value 入力された名前。
 * @returns 文字数。
 */
export function nameLength(value: string): number {
  return textLength(value);
}

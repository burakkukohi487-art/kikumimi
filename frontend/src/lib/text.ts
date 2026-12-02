/**
 * 名前の文字数を、backend と同じ数え方で返す。
 *
 * HTML の `maxLength` や `String.length` は UTF-16 の単位で数えるので、「𠮷」や絵文字のような
 * 文字を2つに数え、backend が受け付ける長さの名前を入力できなくしてしまう。backend の検証
 * (NFC にそろえ、前後の空白を除いて、文字(コードポイント)で数える)と同じにする。
 *
 * @param value 入力された名前。
 * @returns 文字数。
 */
export function nameLength(value: string): number {
  return Array.from(value.normalize("NFC").trim()).length;
}

import Link from "next/link";

/**
 * 見つからない画面。
 *
 * 所属していないグループと存在しないグループで、同じ画面を出す。違いがあると、
 * 他のグループの存在が分かってしまう(FR-031)。そのためグループの情報は一切出さない。
 */
export default function NotFound() {
  return (
    <main className="admin">
      <h1>ページが見つかりません</h1>
      <p>URL を確かめるか、一覧から開き直してください。</p>
      <p>
        <Link href="/admin">管理画面のトップへ</Link>
      </p>
    </main>
  );
}

/** API の応答の型。contracts/api.md と一致させる。 */

export type Me = { id: string; name: string; email: string };

export type Role = "owner" | "member";

export type Group = { id: string; name: string; role: Role };

/** 期限切れの管理者用コードは、API が `not_issued` として返すので画面には現れない(FR-048)。 */
export type EntryStatus = "not_issued" | "active" | "disabled";

export type DisabledReason = "manual" | "too_many_failures" | null;

export type ResidentEntry = {
  url: string;
  prefilled_url?: string | null;
  code: string | null;
  status: EntryStatus;
  disabled_reason: DisabledReason;
};

export type AdminEntry = {
  url: string;
  code: string | null;
  status: EntryStatus;
  expires_at: string | null;
  disabled_reason: DisabledReason;
};

/** `admin` はオーナーのときだけ含まれる。 */
export type Entries = { resident: ResidentEntry; admin?: AdminEntry };

export type ResidentSummary = { id: string; name: string; created_at: string };

export type Notifications = {
  pending_join_requests: number;
  pending_name_requests: number;
  disabled_entries: ("resident" | "admin")[];
  /** 005: 未対応の要望の数。オーナーとメンバーで同じ値(FR-015)。 */
  open_wishes: number;
  /** 005: 未確認の体調の記録の数と、そのうちマイナスの答えを含むものの数(FR-015)。 */
  unconfirmed_health_checks: number;
  unconfirmed_negative_health_checks: number;
};

/** 管理者の名前は重複しうるので、見分けるためにメールアドレスも持つ(FR-043)。 */
export type Member = { admin_id: string; name: string; email: string; role: Role };

export type JoinRequestForOwner = { id: string; name: string; email: string; created_at: string };

/** 管理者用の入口を開いた時点の自分の状態(FR-045)。`none` ではグループの情報を持たない。 */
export type JoinStatus =
  | { status: "already_member"; group_name: string; group_id: string }
  | { status: "pending"; group_name: string }
  | { status: "none" };

export type MyJoinRequest = {
  id: string;
  group_name: string;
  status: "pending" | "approved" | "rejected";
  created_at: string;
};

export type NameRequest = { id: string; name: string; created_at: string };

// ---------- 005: 体調の記録と要望(specs/005-health-requests/contracts/api.md) ----------

/** 一覧の1ページ。50件ずつ読み込み、続きがあれば `has_more` が true になる。 */
export type Page<T> = { items: T[]; has_more: boolean };

/** 管理者を指す最小の情報。対応や確認をした人の表示に使う。 */
export type AdminRef = { id: string; name: string };

export type ResidentRef = { id: string; name: string };

export type WishCategory = "talk" | "drink" | "room_temp" | "health" | "other";

export type WishStatus = "open" | "done";

/** 利用者の端末に返す要望。対応した管理者は含まない。 */
export type DeviceWish = {
  id: string;
  category: WishCategory;
  note: string | null;
  status: WishStatus;
  created_at: string;
};

export type DeviceHome = { checked_today: boolean; wishes: DeviceWish[] };

/** 利用者の端末に返す質問。どの答えがマイナスかは含まない(research R3)。 */
export type DeviceHealthQuestions = {
  question_set_id: string;
  questions: { text: string; choices: string[] }[];
};

export type HealthCheckCreated = { id: string; has_negative: boolean };

export type HealthAnswer = { question: string; answer: string; negative: boolean };

export type HealthCheckItem = {
  id: string;
  resident: ResidentRef;
  created_at: string;
  answers: HealthAnswer[];
  has_negative: boolean;
  note: string | null;
  confirmed_by: AdminRef | null;
  confirmed_at: string | null;
};

export type HealthCheckFilter =
  | "all"
  | "unconfirmed"
  | "negative"
  | "negative_unconfirmed"
  | "negative_confirmed";

export type WishItem = {
  id: string;
  resident: ResidentRef;
  category: WishCategory;
  note: string | null;
  status: WishStatus;
  created_at: string;
  done_by: AdminRef | null;
  done_at: string | null;
};

export type HealthChoice = { text: string; negative: boolean };

export type HealthQuestion = { text: string; choices: HealthChoice[] };

export type HealthQuestionSet = { version: number; questions: HealthQuestion[] };

export type DeviceState =
  | { state: "none" }
  | { state: "registered"; name: string }
  | { state: "pending" }
  | { state: "rejected"; entry_token: string }
  | { state: "unregistered"; entry_token: string };

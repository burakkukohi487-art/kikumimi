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

export type DeviceState =
  | { state: "none" }
  | { state: "registered"; name: string }
  | { state: "pending" }
  | { state: "rejected"; entry_token: string }
  | { state: "unregistered"; entry_token: string };

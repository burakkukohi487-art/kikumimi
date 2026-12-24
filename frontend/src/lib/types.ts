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

/** 会話の中の1回の発言(specs/002-ai-chat/contracts/api.md)。 */
export type ChatMessage = {
  role: "resident" | "ai";
  kind: "message" | "greeting" | "farewell";
  content: string;
  /** 推論が途中で失敗し、返事が途中までのときに true。 */
  interrupted: boolean;
  created_at: string;
};

/** 利用者の終わっていない会話。 */
export type Conversation = {
  id: string;
  started_at: string;
  /** 返事を作っている途中か。再読み込みした画面は、この間は取り直して待つ。 */
  generating: boolean;
  messages: ChatMessage[];
};

/** 会話の終わり方。null なら会話中。 */
export type ConversationEndReason = "resident" | "idle" | null;

/** 管理画面の会話の一覧の1行。 */
export type ConversationSummary = {
  id: string;
  started_at: string;
  ended_at: string | null;
  end_reason: ConversationEndReason;
  /** 利用者の発言の数。 */
  turns: number;
};

/** 利用者の会話の一覧(新しい順)。 */
export type ConversationList = {
  resident: { id: string; name: string };
  conversations: ConversationSummary[];
};

/** 管理画面で見る会話の全文。 */
export type ConversationDetail = {
  id: string;
  resident: { id: string; name: string };
  started_at: string;
  ended_at: string | null;
  end_reason: ConversationEndReason;
  generating: boolean;
  messages: ChatMessage[];
};

/** 送信の応答のストリーム(NDJSON)の1行。 */
export type ChatEvent =
  | { type: "accepted" }
  | { type: "waiting" }
  | { type: "delta"; text: string }
  | { type: "done" }
  | {
      type: "error";
      code: "busy" | "llm_unavailable" | "conversation_gone";
      /** true なら、ここまでの返事は保存された。 */
      partial: boolean;
    };

export type Block = {
  id: number;
  kind: string;
  level: number | null;
  confidence: number;
  preview: string;
  evidence?: string[];
  review_required?: boolean;
};

export type Entry = {
  id: number;
  raw: string;
  type: string;
  missing: string[];
  possible_duplicate: boolean;
};

export type Analysis = {
  inventory: Record<string, number>;
  blocks: Block[];
  links: { kind: string; number: string; state: 'mapped' | 'review' }[];
  warnings: string[];
  bibliography: Entry[];
  source_digest: string;
  cover_state: "present" | "uncertain" | "absent";
  existing_cover: { city_line: string; preview: string[]; last_block: number } | null;
};

export type FormatOptions = {
  source_digest?: string;
  overrides?: Record<string, { kind: string; level: number }>;
  bibliography_approvals?: Record<string, Record<string, string>>;
  tables?: boolean;
  drawings?: boolean;
  references?: boolean;
  bibliography?: boolean;
  toc?: boolean;
  toc_depth?: number;
  offer_table_title_edits?: boolean;
  table_title_edits?: { digest: string; titles: Record<string, string> };
};

export type PendingTableTitles = {
  digest: string;
  slots: { id: number; number: string; preview: string }[];
};

export type ExportInfo = {
  pending_table_titles?: PendingTableTitles | null;
  table_titles_written?: number;
  audit: { status: 'PASS'; verified: string[]; word_layout: 'UNVERIFIED' };
  warnings: string[];
  field_update_state: 'pending_word' | 'estimated';
  has_toc: boolean;
  independent_acceptance?: { status: 'PASS' | 'REVIEW' | 'FAIL'; issues: { code: string; severity: string }[]; rendered_layout: 'UNVERIFIED' };
};

export type Request = {
  jobId: number;
  type: 'analyze' | 'format';
  bytes: ArrayBuffer;
  options?: FormatOptions;
};

type Measurements = { initMs: number; processingMs: number; wasmBytes: number };

export type Reply =
  | { jobId: number; type: 'progress'; phase: 'runtime' | 'analyze' | 'format' }
  | { jobId: number; type: 'error'; code: 'read' | 'package' | 'runtime' | 'python' | 'worker' | 'export'; message: string }
  | { jobId: number; type: 'analysis'; analysis: Analysis; measurements: Measurements }
  | { jobId: number; type: 'export'; info: ExportInfo; bytes: ArrayBuffer; measurements: Measurements };

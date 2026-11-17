/**
 * Drafts kept on the phone until a registration/visit is submitted (task E7-4), so a weak
 * network, a reload or a closed tab never loses photos that were already taken.
 *
 * Stored in IndexedDB (photos are too big for localStorage). Photos are kept as ArrayBuffer +
 * type rather than Blob: some iOS Safari versions have failed to store Blobs in IndexedDB.
 * Contains only what the user
 * entered and captured: never login tokens or the tag token. Drafts older than DRAFT_TTL_DAYS
 * are removed on startup.
 */
import type { UploadedImage } from "@geo/api-client";

export const DRAFT_TTL_DAYS = 7;
const DB_NAME = "geo-drafts";
const STORE = "drafts";

export interface DraftPhoto {
  id: string;
  kind: "VISIT_PHOTO" | "LABEL_PHOTO";
  data: ArrayBuffer;
  type: string;
  capturedAt: string;
  width: number;
  height: number;
  blurScore: number;
  /** Set once the upload has completed on the server. */
  uploaded?: UploadedImage;
}

export interface Draft {
  /** e.g. "register:TG-0042" or "verify:<asset id>" — never the tag token. */
  id: string;
  updatedAt: string;
  fields: Record<string, unknown>;
  photos: DraftPhoto[];
}

/** Photo bytes for storing in a draft (FileReader: supported by every browser we target). */
export function photoData(blob: Blob): Promise<Pick<DraftPhoto, "data" | "type">> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      resolve({ data: reader.result as ArrayBuffer, type: blob.type });
    };
    reader.onerror = () => {
      reject(reader.error ?? new Error("Could not read the photo"));
    };
    reader.readAsArrayBuffer(blob);
  });
}

/** Rebuild the photo for preview or upload. */
export function photoBlob(photo: Pick<DraftPhoto, "data" | "type">): Blob {
  return new Blob([photo.data], { type: photo.type });
}

function openDb(): Promise<IDBDatabase> {
  return new Promise((resolve, reject) => {
    const req = indexedDB.open(DB_NAME, 1);
    req.onupgradeneeded = () => {
      req.result.createObjectStore(STORE, { keyPath: "id" });
    };
    req.onsuccess = () => {
      resolve(req.result);
    };
    req.onerror = () => {
      reject(req.error ?? new Error("IndexedDB unavailable"));
    };
  });
}

async function run<T>(
  mode: IDBTransactionMode,
  work: (store: IDBObjectStore) => IDBRequest<T>,
): Promise<T> {
  const db = await openDb();
  try {
    return await new Promise<T>((resolve, reject) => {
      const tx = db.transaction(STORE, mode);
      const req = work(tx.objectStore(STORE));
      tx.oncomplete = () => {
        resolve(req.result);
      };
      tx.onerror = () => {
        reject(tx.error ?? new Error("Draft storage failed"));
      };
      tx.onabort = () => {
        reject(tx.error ?? new Error("Draft storage aborted"));
      };
    });
  } finally {
    db.close();
  }
}

export async function saveDraft(draft: Omit<Draft, "updatedAt">): Promise<Draft> {
  const stored: Draft = { ...draft, updatedAt: new Date().toISOString() };
  await run("readwrite", (s) => s.put(stored));
  return stored;
}

export async function loadDraft(id: string): Promise<Draft | null> {
  const found = await run<Draft | undefined>(
    "readonly",
    (s) => s.get(id) as IDBRequest<Draft | undefined>,
  );
  return found ?? null;
}

export async function deleteDraft(id: string): Promise<void> {
  await run("readwrite", (s) => s.delete(id));
}

/** Remove drafts nobody finished within DRAFT_TTL_DAYS. Returns how many were removed. */
export async function purgeOldDrafts(now: Date = new Date()): Promise<number> {
  const all = await run<Draft[]>("readonly", (s) => s.getAll() as IDBRequest<Draft[]>);
  const cutoff = now.getTime() - DRAFT_TTL_DAYS * 24 * 3600 * 1000;
  const old = all.filter((d) => Date.parse(d.updatedAt) < cutoff);
  for (const draft of old) await deleteDraft(draft.id);
  return old.length;
}

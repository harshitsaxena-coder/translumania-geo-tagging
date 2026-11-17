/** Shared by registration and verification: photo upload state and the condition choices. */
import {
  errorMessage,
  uploadPhoto,
  type components,
  type GeoApi,
  type ImageKind,
  type UploadedImage,
  type UploadProgress,
} from "@geo/api-client";
import { useState } from "react";

import type { CapturedPhoto } from "../../capture/imageTools";

export type Condition = components["schemas"]["Condition"];

export const CONDITIONS: { value: Condition; label: string }[] = [
  { value: "GOOD", label: "Good" },
  { value: "NEEDS_SERVICE", label: "Needs service" },
  { value: "DAMAGED", label: "Damaged" },
];

export const conditionLabel = (value: Condition | "" | null | undefined): string =>
  CONDITIONS.find((c) => c.value === value)?.label ?? "—";

/** Upload a captured photo (retry-safe); returns the server's record with quality warnings. */
export function usePhotoUpload(geo: GeoApi, kind: ImageKind) {
  const [progress, setProgress] = useState<UploadProgress | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = async (photo: CapturedPhoto): Promise<UploadedImage | null> => {
    setError(null);
    try {
      return await uploadPhoto(geo, photo.blob, { kind, onProgress: setProgress });
    } catch (err) {
      setError(errorMessage(err));
      return null;
    } finally {
      setProgress(null);
    }
  };
  return { progress, error, run };
}

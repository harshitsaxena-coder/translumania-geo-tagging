/**
 * True when a lazily loaded page's file couldn't be downloaded: the device is offline, or a
 * new release replaced the content-hashed file the open tab still references. Message texts
 * differ per browser (Chrome, Safari, Firefox).
 */
export function isChunkLoadError(error: unknown): boolean {
  return (
    error instanceof Error &&
    /dynamically imported module|Importing a module script failed|error loading dynamically/i.test(
      error.message,
    )
  );
}

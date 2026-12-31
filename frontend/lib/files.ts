/** Save a loaded file on the device under this name. */
export function saveBlob(blob: Blob, name: string): void {
  const url = URL.createObjectURL(blob);
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  // Some browsers read the file only after the click has been handled.
  window.setTimeout(() => URL.revokeObjectURL(url), 60_000);
}

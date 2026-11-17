import { errorMessage } from "@geo/api-client";
import { Alert as Banner, Button, Space } from "antd";
import type { CSSProperties, ReactNode } from "react";

/** A failed load (E12-13): what went wrong, in plain words, with a way to try again. */
export function LoadError({
  error,
  onRetry,
  style,
}: {
  error: unknown;
  onRetry: () => unknown;
  style?: CSSProperties;
}) {
  return (
    <Banner
      type="error"
      showIcon
      title={errorMessage(error)}
      action={
        <Button size="small" onClick={() => void onRetry()}>
          Try again
        </Button>
      }
      style={style}
    />
  );
}

/** Table empty text (E12-13): says whether filters hide rows, and offers to clear them. */
export function EmptyText({
  filtered,
  onClear,
  filteredText,
  emptyText,
}: {
  filtered: boolean;
  onClear: () => void;
  filteredText: string;
  emptyText: ReactNode;
}) {
  if (!filtered) return emptyText;
  return (
    <Space orientation="vertical" size={8}>
      <span>{filteredText}</span>
      <Button size="small" onClick={onClear}>
        Clear filters
      </Button>
    </Space>
  );
}

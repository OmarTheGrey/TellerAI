// The full-page state shown while a page connects to the host.
import { RhoMark } from "./Brand";

export function PageLoading({ text }: { text: string }) {
  return (
    <div className="flex min-h-dvh flex-col items-center justify-center gap-4 bg-canvas">
      <RhoMark className="size-12 animate-pulse" />
      <p role="status" className="text-sm font-medium text-muted-foreground">
        {text}
      </p>
    </div>
  );
}

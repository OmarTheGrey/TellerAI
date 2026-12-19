"use client";

import { ChatApp } from "@/components/chat/ChatApp";
import { MOCK, useApi } from "@/lib/useApi";
import { words } from "@/lib/words";

export default function CustomerPage() {
  const api = useApi();
  if (!api)
    return (
      <p role="status" className="p-4">
        {words.loading}
      </p>
    );
  return <ChatApp api={api} mock={MOCK} />;
}

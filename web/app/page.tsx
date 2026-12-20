"use client";

import { PageLoading } from "@/components/brand/PageLoading";
import { ChatApp } from "@/components/chat/ChatApp";
import { MOCK, useApi } from "@/lib/useApi";
import { words } from "@/lib/words";

export default function CustomerPage() {
  const api = useApi();
  if (!api) return <PageLoading text={words.loading} />;
  return <ChatApp api={api} mock={MOCK} />;
}

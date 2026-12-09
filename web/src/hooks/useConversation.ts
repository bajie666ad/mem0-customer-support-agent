"use client";

import { useState, useCallback } from "react";
import type { Conversation, Message } from "@/lib/types";

const initialConversation: Conversation = {
  messages: [],
  customerName: "",
  customerEmail: "",
  isFollowUpMode: false,
};

export function useConversation() {
  const [conversation, setConversation] =
    useState<Conversation>(initialConversation);

  const addCustomerMessage = useCallback((content: string): Message => {
    const message: Message = {
      id: crypto.randomUUID(),
      role: "customer",
      content,
      timestamp: new Date(),
      status: "sent",
    };

    setConversation((prev) => ({
      ...prev,
      messages: [...prev.messages, message],
    }));

    return message;
  }, []);

  const updateMessageStatus = useCallback(
    (
      id: string,
      status: Message["status"],
      response?: string,
      error?: string,
    ) => {
      setConversation((prev) => {
        const messages = prev.messages.map((msg) =>
          msg.id === id ? { ...msg, status, error } : msg,
        );

        // When a customer message completes, append the agent response
        if (status === "completed" && response) {
          const agentMessage: Message = {
            id: crypto.randomUUID(),
            role: "agent",
            content: response,
            timestamp: new Date(),
            status: "completed",
          };
          messages.push(agentMessage);
        }

        return {
          ...prev,
          messages,
          isFollowUpMode: prev.isFollowUpMode || status === "completed",
        };
      });
    },
    [],
  );

  const setCustomerInfo = useCallback((name: string, email: string) => {
    setConversation((prev) => ({
      ...prev,
      customerName: name,
      customerEmail: email,
    }));
  }, []);

  const upsertStreamingReply = useCallback(
    (customerMsgId: string, text: string, done: boolean) => {
      setConversation((prev) => {
        const messages = prev.messages.map((msg) =>
          msg.id === customerMsgId
            ? { ...msg, status: done ? ("completed" as const) : ("processing" as const) }
            : msg,
        );
        const streamId = `stream-${customerMsgId}`;
        const existingIdx = messages.findIndex((m) => m.id === streamId);
        if (existingIdx >= 0) {
          messages[existingIdx] = {
            ...messages[existingIdx],
            content: text,
            status: done ? "completed" : "processing",
          };
        } else if (text) {
          messages.push({
            id: streamId,
            role: "agent",
            content: text,
            timestamp: new Date(),
            status: done ? "completed" : "processing",
          });
        }
        return {
          ...prev,
          messages,
          isFollowUpMode: prev.isFollowUpMode || done,
        };
      });
    },
    [],
  );

  return {
    conversation,
    addCustomerMessage,
    updateMessageStatus,
    setCustomerInfo,
    upsertStreamingReply,
  };
}

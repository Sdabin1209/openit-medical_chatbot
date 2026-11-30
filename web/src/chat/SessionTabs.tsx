import { useState, type ReactNode } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components/Tabs";
import type { SessionStatus } from "../sessionStatus";
import type { Notice } from "./useConversation";

type Side = "chat" | "form";

/** What the conversation side can tell that the patient should not miss. */
export interface News {
  replies: number;
  notice: Notice | null;
  status: SessionStatus;
}

interface Props {
  chat(visible: boolean): ReactNode;
  form(visible: boolean): ReactNode;
  news: News;
  /** Counts the requests to show the conversation (a revisit was sent from the form). */
  chatRequests: number;
}

/** The mark for what came since `seen`, or null. */
function markOf(news: News, seen: News): string | null {
  if (news.replies > seen.replies) return "새 답";
  const notice = news.notice !== null && news.notice !== seen.notice;
  return notice || news.status !== seen.status ? "알림" : null;
}

/** The narrow screen. Both panels stay mounted, so changing the tab never stops a stream. */
export function SessionTabs({ chat, form, news, chatRequests }: Props) {
  const [side, setSide] = useState<Side>("chat");
  /** What the conversation side showed when it was last left. */
  const [seen, setSeen] = useState(news);
  // Switched in this render, not after it: the conversation is visible when its focus moves.
  const [requests, setRequests] = useState(chatRequests);
  if (requests !== chatRequests) {
    setRequests(chatRequests);
    setSide("chat");
  }
  const mark = side === "form" ? markOf(news, seen) : null;

  return (
    <Tabs
      className="session-tabs"
      selectedKey={side}
      onSelectionChange={(key) => {
        setSide(key as Side);
        setSeen(news);
      }}
    >
      <TabList aria-label="보기" className="tab-list">
        <Tab id="chat" className="tab">
          대화
          {mark !== null && <span className="tab-new">{mark}</span>}
        </Tab>
        <Tab id="form" className="tab">
          문진표
        </Tab>
      </TabList>
      <TabPanel id="chat" className="session-panel session-panel--chat" shouldForceMount hidden={side !== "chat"}>
        {chat(side === "chat")}
      </TabPanel>
      <TabPanel id="form" className="session-panel session-panel--form" shouldForceMount hidden={side !== "form"}>
        {form(side === "form")}
      </TabPanel>
    </Tabs>
  );
}

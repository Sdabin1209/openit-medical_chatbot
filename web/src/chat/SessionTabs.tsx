import { useState, type ReactNode } from "react";
import { Tab, TabList, TabPanel, Tabs } from "react-aria-components/Tabs";

type Side = "chat" | "form";

interface Props {
  chat(visible: boolean): ReactNode;
  form(visible: boolean): ReactNode;
  /** Replies so far; one that arrives while the form is shown marks the conversation tab. */
  replies: number;
}

/** The narrow screen. Both panels stay mounted, so changing the tab never stops a stream. */
export function SessionTabs({ chat, form, replies }: Props) {
  const [side, setSide] = useState<Side>("chat");
  const [seen, setSeen] = useState(replies);
  const unread = side === "form" && replies > seen;

  return (
    <Tabs
      className="session-tabs"
      selectedKey={side}
      onSelectionChange={(key) => {
        setSide(key as Side);
        setSeen(replies);
      }}
    >
      <TabList aria-label="보기" className="tab-list">
        <Tab id="chat" className="tab">
          대화
          {unread && <span className="tab-new">새 답</span>}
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

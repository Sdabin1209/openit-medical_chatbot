import { useState } from "react";
import { Link, useParams } from "react-router";
import { useSession } from "../auth";
import { ChatPanel } from "../chat/ChatPanel";
import { FormPanel } from "../chat/FormPanel";
import { SessionGone } from "../chat/SessionGone";
import { SessionStrip } from "../session/SessionStrip";
import { SessionTabs } from "../chat/SessionTabs";
import { useConversation } from "../chat/useConversation";
import { PageTitle } from "../PageTitle";
import { useMediaQuery } from "../useMediaQuery";

/** From this width the conversation and the form stand side by side (Q88); chat.css agrees. */
const SIDE_BY_SIDE = "(min-width: 900px)";

/** The questionnaire screen: the conversation beside the form it fills. */
export function SessionPage() {
  const { sessionId = "" } = useParams();
  // A new session is a new screen: no state carries over.
  return <Session key={sessionId} sessionId={sessionId} />;
}

function Session({ sessionId }: { sessionId: string }) {
  const { csrf } = useSession();
  const talk = useConversation(sessionId, csrf);
  const wide = useMediaQuery(SIDE_BY_SIDE);
  /** Revisits sent from the form: each brings the conversation into view, with the focus there. */
  const [revisits, setRevisits] = useState(0);

  if (talk.phase === "gone") return <SessionGone />;
  const title = <PageTitle name="문진 대화" />;
  if (talk.phase === "loading") {
    return (
      <>
        {title}
        <p role="status">불러오는 중입니다.</p>
      </>
    );
  }
  if (talk.phase === "failed") {
    return (
      <>
        {title}
        <p role="alert">문진을 불러오지 못했습니다. 잠시 뒤에 페이지를 새로고침해 주세요.</p>
        <Link to="/">문진 목록으로</Link>
      </>
    );
  }
  const onRevisit = (itemId: string): boolean => {
    const sent = talk.revisit(itemId);
    if (sent) setRevisits((count) => count + 1);
    return sent;
  };
  const chat = (visible: boolean) => <ChatPanel talk={talk} visible={visible} focusRequests={revisits} />;
  const form = (visible: boolean) => <FormPanel talk={talk} visible={visible} onRevisit={onRevisit} />;
  return (
    <div className="session">
      {title}
      <h1 className="visually-hidden">문진</h1>
      {/* Above the tabs on a narrow screen, so either tab shows it. It moves with each reading of the form. */}
      <SessionStrip status={talk.status} progress={talk.page?.progress ?? null} />
      {wide ? (
        <div className="session-columns">
          <section aria-label="대화" className="session-column">
            {chat(true)}
          </section>
          {/* It scrolls on its own, so the keyboard has to reach it. */}
          <section aria-label="문진표" className="session-column session-column--form" tabIndex={0}>
            {form(true)}
          </section>
        </div>
      ) : (
        <SessionTabs
          chat={chat}
          form={form}
          news={{ replies: talk.replies, notice: talk.notice, status: talk.status }}
          chatRequests={revisits}
        />
      )}
      <p className="visually-hidden" aria-live="polite" data-testid="announcer">
        {talk.announcement}
      </p>
    </div>
  );
}

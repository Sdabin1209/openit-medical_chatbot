import { BotIcon } from "../brand/BotIcon";
import { PageTitle } from "../PageTitle";
import { loginHref } from "./loginLink";
import { SignedOutFrame } from "./SignedOutFrame";
import "./pages.css";

/**
 * The welcome page, shown to a visitor who is not logged in. No automatic redirect: login asks for
 * the password. The steps say only what the service does: the chat, the form (Q98), a revisit (Q97).
 */
export function LoginPage({ next }: { next: string }) {
  return (
    <SignedOutFrame wide>
      <PageTitle name="로그인" />
      <div className="welcome">
        <BotIcon className="start-icon" />
        <h1 className="start-title">건강 문진 도우미</h1>
        <p className="start-text">
          AI와 대화하며 건강 문진을 작성해요.
          <br />
          이용하려면 로그인해 주세요.
        </p>
        <a className="button button--start" href={loginHref(next)}>
          로그인
        </a>
        <p className="welcome-note">
          처음이라면 로그인 화면에서 가입할 수 있어요. 가입한 뒤 관리자가 승인하면 이용할 수 있어요.
        </p>
      </div>
      <h2 className="steps-title" id="steps-title">
        이용 순서
      </h2>
      <ol className="steps" aria-labelledby="steps-title">
        {STEPS.map(([title, text], index) => (
          <li className="step" key={title}>
            <span className="step-number" aria-hidden="true">
              {index + 1}
            </span>
            <h3 className="step-title">{title}</h3>
            <p className="step-text">{text}</p>
          </li>
        ))}
      </ol>
    </SignedOutFrame>
  );
}

const STEPS: [title: string, text: string][] = [
  ["대화로 답해요", "문진 도우미가 하나씩 묻고, 말하듯 답하면 돼요."],
  ["문진표가 채워져요", "답한 내용이 공식 문진표 모양으로 바로 정리돼요."],
  ["다시 답할 수 있어요", "문진표에서 문항을 고르면 그 문항을 다시 물어봐요."],
];

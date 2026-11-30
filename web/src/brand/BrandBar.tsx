import logo from "../assets/brand/openit-logo.png";
import seal from "../assets/brand/yonsei-seal.png";
import "./brand.css";

/**
 * The left of the top bar: the two logos, each a link to its site (Q99), and the product's title.
 * The links open a new tab so a patient does not leave a conversation by accident, and say so in
 * their names (WCAG G201); no referrer, because the page's address names the session. Not a heading:
 * each page has its own.
 */
export function BrandBar() {
  return (
    <div className="brand-bar">
      <div className="brand-logos">
        <BrandLink href="https://mirae.yonsei.ac.kr/">
          {/* The files' own sizes; CSS scales them, the box is kept while they load. */}
          <img className="brand-seal" src={seal} alt="연세대학교 미래캠퍼스 누리집" width={112} height={112} />
        </BrandLink>
        <span className="brand-divider" aria-hidden="true" />
        <BrandLink href="https://www.openit.co.kr/">
          <img className="brand-logo" src={logo} alt="오픈잇 누리집" width={220} height={63} />
        </BrandLink>
      </div>
      <p className="brand-title">건강 문진 도우미</p>
    </div>
  );
}

function BrandLink({ href, children }: { href: string; children: React.ReactNode }) {
  return (
    <a className="brand-link" href={href} target="_blank" rel="noopener noreferrer">
      {children}
      <span className="visually-hidden">(새 창)</span>
    </a>
  );
}

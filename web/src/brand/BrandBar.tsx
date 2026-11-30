import logo from "../assets/brand/openit-logo.png";
import seal from "../assets/brand/yonsei-seal.png";
import "./brand.css";

/**
 * The left of the top bar: the two logos, named for screen readers, and the product's title. Not a
 * link: the menu beside it has "문진 목록" for the way home. Not a heading: each page has its own.
 */
export function BrandBar() {
  return (
    <div className="brand-bar">
      <div className="brand-logos">
        {/* The files' own sizes; CSS scales them, the box is kept while they load. */}
        <img className="brand-seal" src={seal} alt="연세대학교" width={112} height={112} />
        <span className="brand-divider" aria-hidden="true" />
        <img className="brand-logo" src={logo} alt="오픈잇" width={220} height={63} />
      </div>
      <p className="brand-title">건강 문진 도우미</p>
    </div>
  );
}

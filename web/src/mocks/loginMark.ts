/**
 * The mark the dev server's `/auth/login` puts on the address it sends the browser back to (mock
 * mode only): the mock layer then counts the visitor as logged in. Apart, so the Vite config can
 * import it without the browser code.
 */
export const LOGIN_MARK = "#mock-login";

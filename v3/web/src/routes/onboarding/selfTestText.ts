/**
 * The public address self-test in the page's language, for the setup wizard
 * and Settings › Access & sign-in alike: the hub sends a code and the values
 * it names (issue 734), the words are `CloudStep.messages`.
 */
import type { SelfTestResult } from "../../lib/api/client";
import type { cloudStepMessages } from "./CloudStep.messages";

type Texts = (typeof cloudStepMessages.byLocale)["en"];
type Check = SelfTestResult["checks"][number];
type ResultCode = Check["code"];

/** The self-test's checks by id. */
export function checkLabels(t: Texts): Record<string, string> {
  return {
    discovery: t.checkDiscovery,
    mcp: t.checkMcp,
    gateway: t.checkGateway,
    admin_private: t.checkAdminPrivate,
    dashboard_private: t.checkDashboardPrivate,
  };
}

/** Codes for a request that got no answer at all. */
const NO_ANSWER: ReadonlySet<ResultCode> = new Set(["no_answer", "too_slow", "connect_failed"]);

/**
 * One result of the self-test in the page's language, from the hub's code
 * and the values it names (issue 734); `what` is the part a "stays private"
 * check is about. `null` for a code this page does not know, so the caller
 * keeps the hub's English sentence.
 */
function resultText(
  code: ResultCode,
  params: Readonly<Record<string, string>>,
  t: Texts,
  what: string,
): string | null {
  const value = (key: string) => params[key] ?? "";
  // An older hub does not name it.
  const port = params.port ?? "8422";
  switch (code) {
    case "signin_found":
      return t.signinFound(value("issuer"));
    case "ai_connection_answers":
      return t.aiConnectionAnswers;
    case "gateway_answers":
      return t.gatewayAnswers;
    case "gateway_not_answering":
      return t.gatewayNotAnswering(value("url"), value("status"), port);
    case "stays_private":
      return t.staysPrivate(what);
    case "redirected":
      return t.redirected(value("url"), value("location"));
    case "cloud_access_off":
      return t.cloudAccessOff;
    case "wrong_status":
      return t.wrongStatus(value("url"), value("status"));
    case "not_signin_details":
      return t.notSigninDetails(value("url"));
    case "other_issuer":
      return value("seen")
        ? t.otherIssuer(value("url"), value("seen"), value("issuer"))
        : t.noIssuer(value("url"), value("issuer"));
    case "no_sign_in_request":
      return t.noSignInRequest(value("url"), value("status"));
    case "exposed":
      return t.exposed(what, port, params.hub_port ?? "8420");
    case "not_refused":
      return t.notRefused(value("url"), t.answerStatus(value("status")), what, port);
    case "not_refused_redirect":
      return t.notRefused(
        value("url"),
        t.answerRedirect(value("status"), value("location")),
        what,
        port,
      );
    case "not_refused_sign_in":
      return t.notRefused(value("url"), t.answerSignIn(value("status")), what, port);
    case "no_answer":
      return t.noAnswer(value("url"), value("seconds"));
    case "too_slow":
      return t.tooSlow(value("address"), value("seconds"));
    case "connect_failed":
      return t.connectFailed(value("url"), value("reason"));
    case "not_https":
      return t.notHttps(value("address"));
    case "bad_port":
      return t.badPort(value("address"));
    case "not_resolving":
      return t.notResolving(value("host"));
    case "not_public":
      return t.notPublic(value("host"), value("addresses"));
    case "nothing_to_check":
      return t.nothingToCheck;
    default:
      return null;
  }
}

/** What one check found, in the page's language. */
export function checkText(check: Check, t: Texts): string {
  const isPrivate = check.id === "admin_private" || check.id === "dashboard_private";
  const what = check.id === "admin_private" ? t.adminArea : t.dashboardArea;
  const text = resultText(check.code, check.params, t, what);
  if (text === null) return check.detail;
  // No answer on the admin or dashboard side proves nothing about privacy.
  return isPrivate && NO_ANSWER.has(check.code) ? t.unconfirmed(what, text) : text;
}

/** Why the self-test did not pass, in the page's language: its first failed
 * check, or why nothing could be checked. */
export function failureText(result: SelfTestResult, t: Texts): string {
  const failed = result.checks.find((check) => !check.passed);
  if (failed) return checkText(failed, t);
  const text = result.error_code ? resultText(result.error_code, result.error_params, t, "") : null;
  return text ?? result.error;
}

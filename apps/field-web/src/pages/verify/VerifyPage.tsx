import { errorMessage, unwrap } from "@geo/api-client";
import { useEffect, useRef, useState } from "react";
import { Link, useParams } from "react-router";

import { useGeo } from "@geo/react-session";

import { canonicalCode } from "../code/code";
import { Shell } from "../common/ui";
import { Loading } from "../Loading";
import { TAG_TOKEN } from "../TagPage";
import type { Asset, Identification } from "./model";
import { VerifyFlow } from "./VerifyFlow";

type Phase =
  | { kind: "loading" }
  | { kind: "blocked"; title: string; message: string }
  | { kind: "ready"; asset: Asset; identification: Identification };

/**
 * Engineer verification from a tag tap (/t/:token/verify) or from the tag's typed code
 * (/code/:code/verify, E10-5).
 */
export default function VerifyPage() {
  const params = useParams();
  const token = params.token ?? "";
  const code = params.code === undefined ? null : canonicalCode(params.code);
  const typed = params.code !== undefined;
  const back = typed ? "/code" : `/t/${token}`;
  const geo = useGeo();
  const [phase, setPhase] = useState<Phase>({ kind: "loading" });
  const started = useRef(false);

  // Check the tag still points at a console this engineer can verify.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    if (typed ? !code : !TAG_TOKEN.test(token)) {
      queueMicrotask(() => {
        setPhase({
          kind: "blocked",
          title: "Invalid tag",
          message: "Tap the tag again, or type the code printed next to it.",
        });
      });
      return;
    }
    void (async () => {
      try {
        const res = unwrap(
          code
            ? await geo.api.POST("/api/v1/tags/lookup", { body: { code } })
            : await geo.api.POST("/api/v1/tags/resolve", { body: { token } }),
        );
        if (res.next_action !== "verify" || !res.asset) {
          setPhase({ kind: "blocked", title: "Can't verify this tag", message: res.message });
          return;
        }
        const tagCode = res.tag.code;
        setPhase({
          kind: "ready",
          asset: res.asset,
          identification: code
            ? { method: "TAG_CODE", tagCode }
            : { method: "NFC", token, tagCode },
        });
      } catch (err) {
        setPhase({ kind: "blocked", title: "Couldn't open this tag", message: errorMessage(err) });
      }
    })();
  }, [geo, token, code, typed]);

  if (phase.kind === "loading") return <Loading label="Opening verification" />;
  if (phase.kind === "blocked") {
    return (
      <Shell title={phase.title}>
        <div className="alert alert-error" role="alert">
          {phase.message}
        </div>
        <Link to={back} className="btn btn-secondary">
          Back
        </Link>
      </Shell>
    );
  }
  return <VerifyFlow asset={phase.asset} identification={phase.identification} />;
}

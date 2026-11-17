import { FirstTimeTip } from "./FirstTimeTip";

/** First-time tips for each step of registration (E7-6). */
export function RegisterTip({ step }: { step: number }) {
  switch (step) {
    case 0:
      return (
        <FirstTimeTip id="register-label" title="Photograph the label">
          Fill the frame with the white label on the back of the console, straight on, without
          glare. The serial is read from its barcode; you can correct anything on the next screen.
        </FirstTimeTip>
      );
    case 1:
      return (
        <FirstTimeTip id="register-details" title="Check what was read">
          Compare each value with the label. Change anything that is wrong: the change is noted for
          the administrator.
        </FirstTimeTip>
      );
    case 2:
      return (
        <FirstTimeTip id="register-hospital" title="Choose the hospital">
          The nearest hospitals are listed first. If it is missing, add it: an administrator will
          check it.
        </FirstTimeTip>
      );
    case 4:
      return (
        <FirstTimeTip id="register-photo" title="Photograph the console">
          The whole console, in its place, from a few steps back. Photos are taken live and checked
          for blur and light.
        </FirstTimeTip>
      );
    case 5:
      return (
        <FirstTimeTip id="register-review" title="Register at the console">
          Your position is recorded now: register while standing next to the console. Later visits
          are checked against it.
        </FirstTimeTip>
      );
    default:
      return null;
  }
}

/** First-time tips for each step of a verification (E7-6). */
export function VerifyTip({ step }: { step: number }) {
  switch (step) {
    case 0:
      return (
        <FirstTimeTip id="verify-photo" title="A fresh photo, every visit">
          The whole console, in its place. The photo must be taken now: old or repeated photos are
          flagged.
        </FirstTimeTip>
      );
    case 1:
      return (
        <FirstTimeTip id="verify-details" title="Is everything still the same?">
          The values come from the console's record (<em>was:</em> shows the old value when you
          change one). Change only what is different, and choose the condition you see today.
        </FirstTimeTip>
      );
    case 2:
      return (
        <FirstTimeTip id="verify-review" title="Submit at the console">
          Your position is compared with where the console was registered. Submitting away from it
          creates an exception.
        </FirstTimeTip>
      );
    default:
      return null;
  }
}

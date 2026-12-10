import { SourceEvidence } from "../src/app/components/SourceEvidence";
import { SourceDocumentPicker } from "../src/app/components/SourceDocumentPicker";
import { LanguageProvider } from "../src/app/i18n/LanguageContext";
export function EvidenceHarness({ projectId = "project-one", subject = { feedback_id: "feedback-one" } }) {
  return <LanguageProvider><SourceEvidence projectId={projectId} subject={subject} /></LanguageProvider>;
}
export function PickerHarness({ value = "", onChange }) {
  return <LanguageProvider><SourceDocumentPicker projectId="project-one" value={value} onChange={onChange} /></LanguageProvider>;
}

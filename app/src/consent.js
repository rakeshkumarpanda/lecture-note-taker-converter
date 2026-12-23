// The message that tells a class it is being recorded. It must be true, so it follows the AI settings.
const AI_COMPANY = { 'claude-code': 'Claude', 'anthropic-api': 'Claude', chatgpt: 'ChatGPT', gemini: 'Gemini' };
function consentMessage({ localOnly, backend }) {
  const start = 'Hello everyone. I would like to record this class to make study notes for myself. The recording stays on my computer.';
  const where = localOnly ? 'The notes are also written on my computer, so nothing is sent to an AI service.'
    : backend === 'none' ? 'No AI is used, so nothing is sent to an AI service.'
      // Another AI takes over when the chosen one fails, so no single one is promised.
      : `To write the notes, the words that were said and pictures of the slides are sent to an AI service${
        AI_COMPANY[backend] ? ` (${AI_COMPANY[backend]}, or another one if it is not available)` : ''}.`;
  return `${start} ${where} Please tell me now if you do not want to be recorded.`;
}
if (typeof module !== 'undefined') module.exports = { consentMessage };

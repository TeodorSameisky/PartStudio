/* The second step of the sign-in: asks the browser for the security key and sends its answer. */

const find = (id) => document.getElementById(id);
const answer = find("answer");
const problem = find("problem");
const again = find("again");

// Where browsers know this, they ask for the key at once and not for a phone first.
const options = { ...JSON.parse(find("options").textContent), hints: ["security-key"] };

function words(error) {
  if (!window.isSecureContext) return "Browsers allow security keys only on pages with https.";
  if (!window.PublicKeyCredential?.parseRequestOptionsFromJSON) {
    return "This browser cannot use security keys. Please use a current version of Chrome, Edge, Firefox or Safari.";
  }
  if (error.name === "SecurityError") {
    return `Security keys work only at ${options.rpId}, not at this address.`;
  }
  return "The key was not used. Please try again.";
}

function failed(text) {
  problem.textContent = text;
  again.hidden = false;
  again.focus();
}

async function ask() {
  problem.textContent = "";
  again.hidden = true;
  try {
    const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(options);
    const credential = await navigator.credentials.get({ publicKey });
    answer.elements.credential.value = JSON.stringify(credential);
    answer.submit();
  } catch (error) {
    failed(words(error));
  }
}

again.addEventListener("click", ask);
// After a refusal the person decides, so that a wrong key is not asked for again and again.
if (problem.textContent) failed(problem.textContent);
else ask();

"""Review queue MCP App (SPEC-208 deliverable #4).

Attached to the ``review_queue`` tool (:mod:`palaia_hub.gateway.
memory_tools`) via ``meta.ui.resourceUri`` — one proposal after the other
with what it would change and approve/reject, the same decisions as
Memories › Needs review in the dashboard (format spec §8).

Approve/reject calls this vault's ``review_decide`` tool — its exact
mounted name arrives in the ``review_queue`` result's own ``decide_tool``
field, because this page is one static resource shared by every memory of a
profile and cannot know a memory's own tool names — which flips the
proposal's frontmatter ``status`` through the identical
:meth:`~palaia_hub.gateway.vault_protocol.VaultService.review_decide` call
the dashboard's own ``POST /api/vaults/{vault_key}/review/{permalink}/
decision`` REST endpoint uses (:mod:`palaia_hub.dashboard_api`) — "approve
from the app flips the status exactly like the dashboard path" because both
paths are the same one line of code underneath.
"""

from __future__ import annotations

import re

from ...i18n import define_messages
from .shell import render_app_page

RESOURCE_URI = "ui://palaia/review_queue.html"

_TITLE = "palaia · Review queue"

_TEXTS = define_messages(
    "app_review_queue",
    {
        "en": {
            "empty": "Nothing to review.",
            "position": "{current} of {total}",
            "tidy_up": "Tidy up notes",
            "more": "Show everything",
            "no_details": "No details were attached to this proposal.",
            "approve": "Approve",
            "reject": "Reject",
            "approved": "Approved: {title}",
            "rejected": "Rejected: {title}",
        },
        "de": {
            "empty": "Nichts zu prüfen.",
            "position": "{current} von {total}",
            "tidy_up": "Notizen aufräumen",
            "more": "Alles anzeigen",
            "no_details": "Zu diesem Vorschlag gibt es keine Details.",
            "approve": "Genehmigen",
            "reject": "Ablehnen",
            "approved": "Genehmigt: {title}",
            "rejected": "Abgelehnt: {title}",
        },
        "es": {
            "empty": "Nada que revisar.",
            "position": "{current} de {total}",
            "tidy_up": "Ordenar notas",
            "more": "Mostrar todo",
            "no_details": "Esta propuesta no trae detalles.",
            "approve": "Aprobar",
            "reject": "Rechazar",
            "approved": "Aprobada: {title}",
            "rejected": "Rechazada: {title}",
        },
        "fr": {
            "empty": "Rien à vérifier.",
            "position": "{current} sur {total}",
            "tidy_up": "Ranger des notes",
            "more": "Tout afficher",
            "no_details": "Aucun détail n'accompagne cette proposition.",
            "approve": "Approuver",
            "reject": "Rejeter",
            "approved": "Approuvée : {title}",
            "rejected": "Rejetée : {title}",
        },
        "it": {
            "empty": "Niente da controllare.",
            "position": "{current} di {total}",
            "tidy_up": "Riordinare le note",
            "more": "Mostra tutto",
            "no_details": "Questa proposta non ha dettagli.",
            "approve": "Approva",
            "reject": "Rifiuta",
            "approved": "Approvata: {title}",
            "rejected": "Rifiutata: {title}",
        },
    },
)

#: One proposal at a time: what would change, in the proposal's own words
#: without its machine-readable plan, and the two answers. What was decided
#: stays on screen as one line, and the assistant is told.
_SCRIPT_JS = r"""
(function () {
  var LINES = 6;
  var current = 0;
  var decided = [];
  var problem = "";
  var shown = null;

  function plain(text) {
    return text.replace(/\[\[([^\]|]*\|)?([^\]]*)\]\]/g, "$2").replace(/\*\*|`/g, "").trim();
  }

  function describe(body, ui) {
    var lines = body.split("\n").filter(function (line) { return line.trim(); });
    return lines.map(function (line) {
      var kind = /^\s*[-*] /.test(line) ? "text__item" : /^#+ /.test(line) ? "text__head" : "";
      return ui.el("p", kind, plain(line.replace(/^\s*([-*]|#+) /, "")));
    });
  }

  palaiaPanel("palaia-review-queue", function draw(data, ui) {
    var t = ui.t;
    if (shown !== data) { shown = data; current = 0; decided = []; problem = ""; }
    var open = data.proposals.filter(function (p) { return p.status === "proposed"; });
    var proposal = open[current];

    function title(p) {
      return /^Consolidation proposal /.test(p.title) ? t("tidy_up") : p.title;
    }
    var log = decided.map(function (entry) {
      return ui.line(t(entry.decision, { title: title(entry.proposal) }));
    });
    if (!proposal) {
      ui.show.apply(null, log.length ? log : [ui.line(t("empty"))]);
      return;
    }

    var lines = describe(proposal.body, ui);
    var text = ui.el("div", "text", lines.length ? lines.slice(0, LINES) : t("no_details"));
    if (lines.length > LINES) {
      var more = ui.button(t("more"), "plain", function () {
        more.remove();
        lines.slice(LINES).forEach(function (line) { text.append(line); });
      });
      text.append(more);
    }

    function decide(decision) {
      buttons.forEach(function (button) { button.disabled = true; });
      ui.call(data.decide_tool, { permalink: proposal.permalink, decision: decision })
        .then(function () {
          problem = "";
          decided.push({ proposal: proposal, decision: decision });
          current += 1;
          if (ui.canTell()) {
            ui.tell("The user " + decision + " the proposal " + proposal.permalink + ".")
              .catch(function () {});
          }
        }, function (error) { problem = error.message; })
        .then(function () { draw(data, ui); });
    }
    var buttons = [
      ui.button(t("approve"), "primary", function () { decide("approved"); }),
      ui.button(t("reject"), "", function () { decide("rejected"); }),
    ];

    ui.show.apply(null, log.concat([
      ui.head(title(proposal), data.total > 1
        ? t("position", { current: current + 1, total: data.total }) : ""),
      text,
      problem ? ui.line(problem, true) : null,
      data.decide_tool ? ui.el("div", "actions", buttons) : null,
    ]));
  });
})();
"""


#: What a proposal carries for palaia, not for the person deciding: its plan as
#: a JSON block, the old texts of the notes it changes, and the introduction
#: that says how to approve it in a file.
_PLAN = re.compile(r"^```.*?^```[ \t]*$\n?", re.MULTILINE | re.DOTALL)
FILE_ADVICE = "palaia's consolidation suggests the changes below."


def proposal_text(body: str) -> str:
    """A proposal's body as a person reads it."""
    text = _PLAN.sub("", body.split("\n## Pre-images")[0])
    lines = [line for line in text.splitlines() if not line.startswith(FILE_ADVICE)]
    return "\n".join(lines).strip()


def render_review_queue_html() -> str:
    """The review-queue page — identical for every vault (see module docstring)."""
    return render_app_page(title=_TITLE, messages=_TEXTS, script_js=_SCRIPT_JS)


__all__ = ["RESOURCE_URI", "proposal_text", "render_review_queue_html"]

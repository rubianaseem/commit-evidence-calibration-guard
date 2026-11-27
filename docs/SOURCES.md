# Sources and inspiration

Patterns only. No code or text copied. Checked 27 Nov 2026. All were read as web-search extracts unless noted; I did not fetch full pages.

- Systems Lab, "Turn meeting evidence into reviewed CRM updates" (https://becheetah.com/systems-lab/playbooks/meeting-crm-hygiene/): a patch contract with evidence spans, a speaker label is not an authenticated identity, attribution confidence is separate from extraction confidence. I adopted the separation as a provenance tier and a fail-closed default.
- OpenAI cookbook, speaker-aware meeting intelligence notebook (https://github.com/openai/openai-cookbook/blob/main/examples/audio/speaker_aware_meeting_intelligence/speaker_aware_meeting_intelligence.ipynb): treat transcript text as untrusted evidence and cite real segment ids and quotes.
- soror.hr, "After the Sales Meeting: AI for CRM Updates and Follow-Up" (https://blog.soror.hr/en/ai-sales-meeting-follow-up/): an evaluation set should include a malicious instruction in the transcript, a speaker attributed to the wrong person and a record changed after the call.
- Kixie, "Read-Only AI Agent Access to Sales Call Data Is Not Enough" (https://www.kixie.com/sales-blog/read-only-ai-agent-access-sales-call-data/): speaker labels drift; read-only access still allows egress.
- Blue Yonder, "Forecasting evaluation pitfalls" (https://blueyonder.com/blog/2024/forecasting-evaluation-pitfalls): evaluating only on events where an outcome was observed biases the result. I applied the idea to unworked and open deals.
- arXiv 2611.22595, "Lost in the Funnel: Selection-Induced Miscalibration in Ranking and Decision Systems" (search snippet only; I did not read the paper): selection can create miscalibration by reweighting bin errors. It motivated checking calibration per selection arm.
- OWASP LLM01 prompt injection, as cited by the pages above (not read directly).
- GitHub projects seen by description and licence metadata only: mattdp/meddpicc (MIT, MEDDPICC scoring with local storage), rezar771/grounded-crm-assistant and jasrulete/Nexus-CRM (MIT) with prompt-injection evals. No code reused or inspected.
- Public X posts: two read-only searches for recent posts on forecast calibration and injection in CRM returned nothing relevant, so nothing is credited.

Gaps: no LinkedIn coverage on this build. The absence of a public repo combining these pieces is not proof none exists. Vendor claims are not used anywhere.

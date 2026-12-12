import { GoogleGenAI, Type } from '@google/genai';
import type { RepoContextPayload } from './githubService.ts';

function getGeminiClient(): GoogleGenAI {
  const apiKey = process.env['GEMINI_API_KEY'];
  if (!apiKey || apiKey === 'MY_GEMINI_API_KEY') {
    throw new Error('GEMINI_API_KEY sozlanmagan. Settings > Secrets bo‘limini tekshiring.');
  }
  return new GoogleGenAI({
    apiKey,
    httpOptions: {
      headers: {
        'User-Agent': 'aistudio-build',
      },
    },
  });
}

function buildContextPromptBlock(ctx: RepoContextPayload): string {
  const treeBlock = ctx.treePaths.join('\n');
  const filesBlock = ctx.files
    .map((f) => `--- FILE: ${f.path} (${f.size} bytes) ---\n${f.content}`)
    .join('\n\n');

  return `Repozitoriy: ${ctx.owner}/${ctx.repo} (branch: ${ctx.branch})
Asosiy til: ${ctx.language || 'Noma’lum'}
Tavsif: ${ctx.description || 'Tavsif berilmagan'}
Jami fayllar soni: ${ctx.totalFilesCount}
Tahlil qilinayotgan fayllar soni: ${ctx.files.length}

[FAYLLAR DARAXTI (dastlabki ${ctx.treePaths.length} ta)]
${treeBlock}

[ASOSIY FAYLLAR KODI]
${filesBlock}`;
}

function extractReadableGeminiError(err: unknown): string {
  const msg = err instanceof Error ? err.message : String(err);
  if (msg.includes('API_KEY_INVALID') || msg.includes('PERMISSION_DENIED') || msg.includes('403')) {
    return 'Gemini API kaliti yaroqsiz yoki ruxsat berilmagan. Settings > Secrets bo‘limida GEMINI_API_KEY ni tekshiring.';
  }
  if (msg.includes('RESOURCE_EXHAUSTED') || msg.includes('429')) {
    return 'Gemini API so‘rov limiti vaqtincha tugadi. Birozdan so‘ng qayta urinib ko‘ring.';
  }
  return msg || 'Gemini tahlilida kutilmagan xatolik yuz berdi.';
}

export interface AuditFinding {
  id: string;
  title: string;
  category: 'Xavfsizlik' | 'Arxitektura va Kod Sifati' | 'Ishlash Tezligi' | 'UX va Barqarorlik';
  severity: 'Kritik' | 'O‘rta' | 'Past';
  filePath: string;
  lineHint: string;
  description: string;
  impact: string;
  fixSteps: string[];
  suggestedCode: string;
}

export interface RepoAuditResult {
  projectSummary: {
    title: string;
    overview: string;
    techStack: string[];
    architecturePattern: string;
    strengths: string[];
  };
  findings: AuditFinding[];
  migrationReadiness: {
    summary: string;
    blockers: string[];
    recommendedSteps: string[];
  };
  suggestedFeatures: Array<{
    title: string;
    rationale: string;
    complexity: 'Oson' | 'O‘rtacha' | 'Murakkab';
  }>;
}

export async function runFullRepoAudit(ctx: RepoContextPayload): Promise<RepoAuditResult> {
  const ai = getGeminiClient();
  const contextText = buildContextPromptBlock(ctx);

  try {
    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Quyidagi GitHub loyihasini chuqur tekshirib chiq va barcha haqiqiy kamchiliklarni, arxitektura holatini hamda ko'chirish/kengaytirish tavsiyalarini O'zbek tilida taqdim et.\n\n${contextText}`,
      config: {
        systemInstruction:
          'Sen tajribali Senior Software Architect va Security Auditor ekansan. Vazifang: berilgan real kod bazasini sinchiklab tahlil qilib, faqat real fayllar va real kodga tayangan holda O‘zbek tilida (lotin alifbosida) aniq, amaliy audit xulosasi berish. Yo‘q fayllar yoki taxminiy kodlarni o‘ylab topma. Har bir topilgan kamchilik uchun aniq fayl yo‘li (filePath), jiddiylik darajasi, tushunarli izoh va tuzatish kodi (suggestedCode) ber.',
        responseMimeType: 'application/json',
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            projectSummary: {
              type: Type.OBJECT,
              properties: {
                title: { type: Type.STRING, description: 'Loyiha nomi va qisqa sarlavhasi' },
                overview: { type: Type.STRING, description: 'Loyiha nima qilishi haqida 2-3 jumlalik aniq xulosa' },
                techStack: {
                  type: Type.ARRAY,
                  items: { type: Type.STRING },
                  description: 'Ishlatilgan texnologiyalar va kutubxonalar ro‘yxati',
                },
                architecturePattern: { type: Type.STRING, description: 'Arxitektura tuzilishi tavsifi' },
                strengths: {
                  type: Type.ARRAY,
                  items: { type: Type.STRING },
                  description: 'Loyihaning kuchli tomonlari (3-5 ta)',
                },
              },
              required: ['title', 'overview', 'techStack', 'architecturePattern', 'strengths'],
            },
            findings: {
              type: Type.ARRAY,
              description: 'Topilgan kamchiliklar va xatoliklar ro‘yxati (eng muhimlaridan boshlab 5-12 ta)',
              items: {
                type: Type.OBJECT,
                properties: {
                  id: { type: Type.STRING },
                  title: { type: Type.STRING, description: 'Kamchilikning qisqa sarlavhasi' },
                  category: {
                    type: Type.STRING,
                    enum: ['Xavfsizlik', 'Arxitektura va Kod Sifati', 'Ishlash Tezligi', 'UX va Barqarorlik'],
                  },
                  severity: {
                    type: Type.STRING,
                    enum: ['Kritik', 'O‘rta', 'Past'],
                  },
                  filePath: { type: Type.STRING, description: 'Muammo aniqlangan aniq fayl yo‘li' },
                  lineHint: { type: Type.STRING, description: 'Taxminiy funksiya yoki qism nomi' },
                  description: { type: Type.STRING, description: 'Muammoning batafsil texnik izohi' },
                  impact: { type: Type.STRING, description: 'Bu kamchilik nimaga olib kelishi mumkin' },
                  fixSteps: {
                    type: Type.ARRAY,
                    items: { type: Type.STRING },
                    description: 'Tuzatish uchun aniq qadamlar',
                  },
                  suggestedCode: { type: Type.STRING, description: 'Tuzatilgan kod namunasi' },
                },
                required: ['id', 'title', 'category', 'severity', 'filePath', 'lineHint', 'description', 'impact', 'fixSteps', 'suggestedCode'],
              },
            },
            migrationReadiness: {
              type: Type.OBJECT,
              properties: {
                summary: { type: Type.STRING, description: 'Loyihani boshqa muhitga ko‘chirish yoki kengaytirishga tayyorlik holati' },
                blockers: {
                  type: Type.ARRAY,
                  items: { type: Type.STRING },
                  description: 'Ko‘chirishdan oldin hal qilish kerak bo‘lgan to‘siqlar',
                },
                recommendedSteps: {
                  type: Type.ARRAY,
                  items: { type: Type.STRING },
                  description: 'Ko‘chirish va yangilash bo‘yicha bosqichma-bosqich reja',
                },
              },
              required: ['summary', 'blockers', 'recommendedSteps'],
            },
            suggestedFeatures: {
              type: Type.ARRAY,
              description: 'Ushbu loyihaga qo‘shish tavsiya etiladigan 3-5 ta yangi funksiya',
              items: {
                type: Type.OBJECT,
                properties: {
                  title: { type: Type.STRING },
                  rationale: { type: Type.STRING },
                  complexity: { type: Type.STRING, enum: ['Oson', 'O‘rtacha', 'Murakkab'] },
                },
                required: ['title', 'rationale', 'complexity'],
              },
            },
          },
          required: ['projectSummary', 'findings', 'migrationReadiness', 'suggestedFeatures'],
        },
      },
    });

    const rawText = (response.text ?? '{}').trim();
    return JSON.parse(rawText) as RepoAuditResult;
  } catch (err) {
    throw new Error(extractReadableGeminiError(err));
  }
}

export interface FeatureExtensionPlan {
  featureTitle: string;
  summary: string;
  migrationNotes: string[];
  stepByStepPlan: string[];
  filesToCreateOrUpdate: Array<{
    path: string;
    action: 'Yaratish' | 'Yangilash';
    explanation: string;
    code: string;
  }>;
  verificationChecklist: string[];
}

export async function generateFeatureExtension(
  ctx: RepoContextPayload,
  featurePrompt: string,
  targetEnvironment: string,
): Promise<FeatureExtensionPlan> {
  const ai = getGeminiClient();
  const contextText = buildContextPromptBlock(ctx);

  try {
    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Loyiha konteksti:\n${contextText}\n\nFoydalanuvchi talabi (yangi funksiya yoki ko'chirish vazifasi): ${featurePrompt}\nMaqsadli muhit / izoh: ${targetEnvironment || 'Mavjud stek asosida kengaytirish'}\n\nYuqoridagi loyihaning haqiqiy tuzilishi, kutubxonalari va kod uslubiga mos holda tayyor amalga oshirish rejasi va to‘liq ishlaydigan kod modullarini O‘zbek tilida yaratib ber.`,
      config: {
        systemInstruction:
          'Sen Senior Full-Stack muhandissan. Berilgan GitHub loyihasini ko‘chirish va unga yangi funksiya qo‘shish uchun real, loyihaning mavjud stekiga mos (React, Node, Python yoki boshqa aniqlangan stek) to‘liq kod va aniq qadamlarni O‘zbek tilida qaytar. Placeholder yoki yarim-chala kod yozma.',
        responseMimeType: 'application/json',
        responseSchema: {
          type: Type.OBJECT,
          properties: {
            featureTitle: { type: Type.STRING },
            summary: { type: Type.STRING },
            migrationNotes: {
              type: Type.ARRAY,
              items: { type: Type.STRING },
              description: 'Loyihani ko‘chirishda e’tibor berish kerak bo‘lgan texnik nuqtalar',
            },
            stepByStepPlan: {
              type: Type.ARRAY,
              items: { type: Type.STRING },
            },
            filesToCreateOrUpdate: {
              type: Type.ARRAY,
              items: {
                type: Type.OBJECT,
                properties: {
                  path: { type: Type.STRING },
                  action: { type: Type.STRING, enum: ['Yaratish', 'Yangilash'] },
                  explanation: { type: Type.STRING },
                  code: { type: Type.STRING },
                },
                required: ['path', 'action', 'explanation', 'code'],
              },
            },
            verificationChecklist: {
              type: Type.ARRAY,
              items: { type: Type.STRING },
            },
          },
          required: ['featureTitle', 'summary', 'migrationNotes', 'stepByStepPlan', 'filesToCreateOrUpdate', 'verificationChecklist'],
        },
      },
    });

    const rawText = (response.text ?? '{}').trim();
    return JSON.parse(rawText) as FeatureExtensionPlan;
  } catch (err) {
    throw new Error(extractReadableGeminiError(err));
  }
}

export interface ChatHistoryTurn {
  role: 'user' | 'model';
  text: string;
}

export async function answerRepoQuestion(
  ctx: RepoContextPayload,
  history: ChatHistoryTurn[],
  question: string,
): Promise<string> {
  const ai = getGeminiClient();
  const contextText = buildContextPromptBlock(ctx);

  const historyLines = history
    .slice(-8)
    .map((m) => `${m.role === 'user' ? 'Foydalanuvchi' : 'Yordamchi'}: ${m.text}`)
    .join('\n\n');

  try {
    const response = await ai.models.generateContent({
      model: 'gemini-4-hydrogen',
      contents: `Loyiha konteksti:\n${contextText}\n\nOldingi suhbat:\n${historyLines || 'Yo‘q'}\n\nYangi savol: ${question}`,
      config: {
        systemInstruction:
          'Sen ushbu GitHub loyihasi bo‘yicha shaxsiy kod tahlilchisisiz. Barcha javoblarni aniq, tushunarli O‘zbek tilida ber. Javoblarda real fayl nomlari va funksiyalarga murojaat qil. Agar biror fayl kontekstga kirmagan bo‘lsa, buni ochiq ayt.',
      },
    });

    return response.text || 'Javob olib bo‘lmadi.';
  } catch (err) {
    throw new Error(extractReadableGeminiError(err));
  }
}

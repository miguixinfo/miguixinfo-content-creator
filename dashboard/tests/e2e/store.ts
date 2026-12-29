// The example store of the browser tests, made with the real `mcc` and with videos that
// ffmpeg draws here. Nothing of it is in git (INV-1).
import { execFileSync } from 'node:child_process';
import { createHash } from 'node:crypto';
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs';
import { dirname, join, relative } from 'node:path';
import { fileURLToPath } from 'node:url';

export const ROOT = fileURLToPath(new URL('../../../', import.meta.url));
const MCC = join(ROOT, '.venv/bin/mcc');

export const FIRST = 'ejemplo-uno';
export const SECOND = 'proyecto-b';
/** The name the first project is shown with. */
export const FIRST_NAME = 'proyecto-a';

export const HOSTILE = '<img src=x onerror="document.title=\'pwned\'">';
export const LINK = 'Mira https://otra.example/x <a href="https://otra.example">aquí</a>';

/** The videos of each project: title, state, version and length, as the page says them. */
export const EXPECTED = {
  [FIRST]: {
    'Por qué el cielo es azul': ['Aprobado', 'Versión 1 · 0:27'],
    'Si Saturno cayera al mar, flotaría': ['En revisión', 'Versión 1 · 0:24'],
    'Diez datos sobre Marte': ['Rechazado', 'Versión 1 · 0:48'],
    'En Venus, un día dura más que un año': ['Cambiándose', 'Versión 1 · 0:31'],
    'Prueba de rótulos grandes': ['Archivado', 'Sin versión todavía'],
    'Qué hay dentro de un cometa': ['Borrador', 'Sin versión todavía'],
  },
  [SECOND]: {
    [HOSTILE]: ['Borrador', 'Sin versión todavía'],
    [LINK]: ['Cambiándose', 'Sin versión todavía'],
  },
} as const;

export interface Store {
  env: NodeJS.ProcessEnv;
  content: string;
}

interface Card {
  slug: string;
  title: string;
  seconds: number;
  /** Delivered by the old system: approved by its standing order. */
  queued?: boolean;
  /** Without its file: it can only be archived. */
  lost?: boolean;
}

const CARDS: Card[] = [
  { slug: 'cielo-azul', title: 'Por qué el cielo es azul', seconds: 27, queued: true },
  { slug: 'saturno', title: 'Si Saturno cayera al mar, flotaría', seconds: 24 },
  { slug: 'marte', title: 'Diez datos sobre Marte', seconds: 48 },
  { slug: 'venus', title: 'En Venus, un día dura más que un año', seconds: 31 },
  { slug: 'rotulos', title: 'Prueba de rótulos grandes', seconds: 12, lost: true },
];

const ROUTINE = `# Rutina diaria de contenido (@ejemplo.uno)

Encargo de Miguel (2026-03-02): el agente crea y publica sin visto bueno vídeo a vídeo.

## Cada mañana (09:39, Madrid)
1. Revisar la cola.

## Límites
- Un vídeo al día.
- ElevenLabs: hasta 1.000 créditos al día, 15.000 al mes. Apuntar el gasto abajo.
- Nada de salud, finanzas, política, personas reales reconocibles ni imágenes ajenas. Siempre.
`;

function write(path: string, content: string | object) {
  mkdirSync(dirname(path), { recursive: true });
  writeFileSync(path, typeof content === 'string' ? content : JSON.stringify(content));
}

/** The folder of the old system, which `mcc migrate legacy` imports. */
function legacy(folder: string) {
  write(join(folder, 'diario/RUTINA.md'), ROUTINE);
  write(join(folder, 'publicacion/publicados-instagram.json'), []);
  write(join(folder, 'estudio/videos/1.json'), { titulo: 'guion' });
  const queue: object[] = [];
  CARDS.forEach((card, index) => {
    const name = `2026-03-0${index + 1}-${card.slug}`;
    write(join(folder, `cerebro/videos/${name}.json`), {
      titulo: card.title,
      url: '',
      publicado: `2026-03-0${index + 1}`,
      nicho: 'ciencia',
      red: 'instagram',
      tipo: 'short',
      formato: 'mito-desmontado',
      gancho: 'pregunta',
      duracion_s: card.seconds,
      mediciones: [],
      notas: 'Nota inventada.',
    });
    if (card.lost) return;
    const file = `diario/${name}.mp4`;
    execFileSync('ffmpeg', [
      ...['-loglevel', 'error', '-f', 'lavfi', '-i', 'testsrc2=size=108x192:rate=10'],
      // A different length each, so that no two files are the same.
      ...['-t', `${1 + index / 10}`, '-c:v', 'mpeg4', join(folder, file)],
    ]);
    if (card.queued) {
      queue.push({
        cuando: `2026-03-0${index + 1}T13:10`,
        video: file,
        texto: 'publicacion/textos/uno.txt',
        ficha: name,
      });
    }
  });
  write(join(folder, 'diario/cola.json'), queue);
}

interface Listed {
  video_id: string;
  title: string;
}

export function makeStore(folder: string): Store {
  const content = join(folder, 'store');
  const env = {
    PATH: process.env.PATH,
    HOME: join(folder, 'home'),
    MCC_CONTENT_ROOT: content,
    MCC_STATE_DIR: join(folder, 'state'),
  };
  mkdirSync(env.HOME, { recursive: true });
  mkdirSync(content);

  const mcc = <Data>(...args: string[]): Data => {
    try {
      const output = execFileSync(MCC, args, { env, encoding: 'utf8', cwd: env.HOME });
      return (JSON.parse(output) as { data: Data }).data;
    } catch (error) {
      // The envelope says why.
      const { stdout } = error as { stdout?: string };
      throw new Error(`mcc ${args.join(' ')}: ${stdout}`, { cause: error });
    }
  };

  const old = join(folder, 'legacy');
  legacy(old);
  mcc('migrate', 'legacy', '--from', old);
  const at = ['--project', FIRST];
  const imported = mcc<{ items: Listed[] }>('video', 'list', ...at).items;
  const idOf = (title: string) => imported.find((video) => video.title === title)?.video_id ?? '';
  mcc('video', 'reject', idOf('Diez datos sobre Marte'), ...at, '--reason', 'Largo.');
  mcc('video', 'transition', idOf('En Venus, un día dura más que un año'), 'production', ...at);
  mcc('video', 'create', 'cometa', ...at, '--title', 'Qué hay dentro de un cometa');
  // No order renames a project: only the name, so that it does not read like its account.
  const manifest = join(content, 'projects', FIRST, 'project.yaml');
  const named = readFileSync(manifest, 'utf8').replace(/^name: .*$/m, `name: ${FIRST_NAME}`);
  writeFileSync(manifest, named);

  mcc('project', 'create', SECOND, '--kind', 'footage');
  mcc(
    ...['account', 'create', 'cuenta-dos', '--platform', 'youtube', '--handle', 'ejemplo.dos'],
    ...['--timezone', 'Europe/Madrid', '--credential-ref', 'EXAMPLE_REF'],
  );
  mcc('project', 'add-account', SECOND, 'cuenta-dos', '--actor', 'owner');
  const there = ['--project', SECOND];
  mcc('video', 'create', 'hostil', ...there, '--title', HOSTILE);
  const link = mcc<{ video: { id: string } }>(
    ...['video', 'create', 'enlace', ...there, '--title', LINK],
  );
  mcc('video', 'transition', link.video.id, 'production', ...there);
  return { env, content };
}

/** The SHA-256 of every file below a folder, by its path (INV-13). */
export function fingerprints(folder: string): Record<string, string> {
  const files = readdirSync(folder, { recursive: true, withFileTypes: true })
    .filter((entry) => entry.isFile())
    .map((entry) => join(entry.parentPath, entry.name))
    .sort();
  return Object.fromEntries(
    files.map((path) => [
      relative(folder, path),
      createHash('sha256').update(readFileSync(path)).digest('hex'),
    ]),
  );
}

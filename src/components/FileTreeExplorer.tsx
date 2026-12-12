import { useMemo, useState } from 'react';
import { ChevronDown, ChevronRight, FileCode2, Folder, FolderOpen, Search } from 'lucide-react';
import type { GitHubTreeItem } from '../types/studio';
import { formatBytes } from '../lib/oauthOrigin';

interface TreeNode {
  name: string;
  path: string;
  type: 'blob' | 'tree';
  size?: number;
  children: TreeNode[];
}

function buildTree(items: GitHubTreeItem[]): TreeNode[] {
  const root: TreeNode[] = [];
  const dirMap = new Map<string, TreeNode>();

  const ensureDir = (dirPath: string): TreeNode => {
    const existing = dirMap.get(dirPath);
    if (existing) return existing;

    const parts = dirPath.split('/');
    const name = parts[parts.length - 1];
    const node: TreeNode = {
      name,
      path: dirPath,
      type: 'tree',
      children: [],
    };
    dirMap.set(dirPath, node);

    if (parts.length === 1) {
      root.push(node);
    } else {
      const parentPath = parts.slice(0, -1).join('/');
      const parent = ensureDir(parentPath);
      parent.children.push(node);
    }
    return node;
  };

  for (const item of items) {
    if (item.type === 'tree') {
      ensureDir(item.path);
    }
  }

  for (const item of items) {
    if (item.type === 'blob') {
      const parts = item.path.split('/');
      const name = parts[parts.length - 1];
      const fileNode: TreeNode = {
        name,
        path: item.path,
        type: 'blob',
        size: item.size,
        children: [],
      };
      if (parts.length === 1) {
        root.push(fileNode);
      } else {
        const parentPath = parts.slice(0, -1).join('/');
        const parent = ensureDir(parentPath);
        parent.children.push(fileNode);
      }
    }
  }

  const sortNodes = (nodes: TreeNode[]) => {
    nodes.sort((a, b) => {
      if (a.type !== b.type) return a.type === 'tree' ? -1 : 1;
      return a.name.localeCompare(b.name);
    });
    for (const n of nodes) {
      if (n.children.length > 0) sortNodes(n.children);
    }
  };
  sortNodes(root);
  return root;
}

interface FileTreeExplorerProps {
  items: GitHubTreeItem[];
  selectedPath: string | null;
  onSelectFile: (path: string) => void;
  loading: boolean;
}

export function FileTreeExplorer({
  items,
  selectedPath,
  onSelectFile,
  loading,
}: FileTreeExplorerProps) {
  const [query, setQuery] = useState('');
  const [expandedDirs, setExpandedDirs] = useState<Set<string>>(() => new Set(['src', 'app', 'server']));

  const filteredItems = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return items;
    return items.filter((item) => item.type === 'blob' && item.path.toLowerCase().includes(q));
  }, [items, query]);

  const tree = useMemo(() => buildTree(filteredItems), [filteredItems]);

  const toggleDir = (dirPath: string) => {
    setExpandedDirs((prev) => {
      const next = new Set(prev);
      if (next.has(dirPath)) next.delete(dirPath);
      else next.add(dirPath);
      return next;
    });
  };

  const renderNode = (node: TreeNode, depth: number) => {
    const isExpanded = Boolean(query.trim()) || expandedDirs.has(node.path);
    const isSelected = node.type === 'blob' && node.path === selectedPath;

    if (node.type === 'tree') {
      return (
        <div key={node.path}>
          <button
            type="button"
            onClick={() => toggleDir(node.path)}
            style={{ paddingLeft: `${8 + depth * 12}px` }}
            className="flex w-full items-center gap-1.5 rounded-md py-1.5 pr-2 text-left text-xs font-medium text-slate-700 transition-colors hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800/70"
          >
            {isExpanded ? (
              <ChevronDown className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            ) : (
              <ChevronRight className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            )}
            {isExpanded ? (
              <FolderOpen className="h-3.5 w-3.5 shrink-0 text-blue-600 dark:text-blue-400" />
            ) : (
              <Folder className="h-3.5 w-3.5 shrink-0 text-slate-400" />
            )}
            <span className="truncate">{node.name}</span>
          </button>
          {isExpanded && node.children.map((child) => renderNode(child, depth + 1))}
        </div>
      );
    }

    return (
      <button
        key={node.path}
        type="button"
        onClick={() => onSelectFile(node.path)}
        style={{ paddingLeft: `${26 + depth * 12}px` }}
        className={`flex w-full items-center justify-between gap-2 rounded-md py-1.5 pr-2 text-left text-xs transition-colors ${
          isSelected
            ? 'bg-blue-50 font-medium text-blue-700 dark:bg-blue-950/60 dark:text-blue-300'
            : 'text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800/70 dark:hover:text-slate-200'
        }`}
      >
        <span className="flex min-w-0 items-center gap-1.5">
          <FileCode2 className="h-3.5 w-3.5 shrink-0 text-slate-400" />
          <span className="truncate font-mono text-[12px]">{node.name}</span>
        </span>
        {typeof node.size === 'number' && (
          <span className="shrink-0 font-mono text-[11px] text-slate-400 tabular-nums">
            {formatBytes(node.size)}
          </span>
        )}
      </button>
    );
  };

  return (
    <div className="flex h-full flex-col border-r border-slate-200 bg-slate-50/60 dark:border-slate-800 dark:bg-slate-900/40">
      <div className="border-b border-slate-200 p-2.5 dark:border-slate-800">
        <div className="relative">
          <Search className="pointer-events-none absolute left-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-slate-400" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Fayl qidirish..."
            className="w-full rounded-lg border border-slate-200 bg-white py-1.5 pl-8 pr-2.5 text-xs text-slate-900 placeholder:text-slate-400 focus:border-blue-500 focus:outline-none dark:border-slate-700 dark:bg-slate-900 dark:text-slate-100"
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2">
        {loading ? (
          <div className="space-y-2 p-2">
            {Array.from({ length: 8 }).map((_, i) => (
              <div
                key={i}
                className="h-6 animate-pulse rounded bg-slate-200/70 dark:bg-slate-800"
              />
            ))}
          </div>
        ) : tree.length === 0 ? (
          <p className="p-4 text-center text-xs text-slate-500 dark:text-slate-400">
            Fayllar topilmadi.
          </p>
        ) : (
          <div className="space-y-0.5">{tree.map((node) => renderNode(node, 0))}</div>
        )}
      </div>
    </div>
  );
}

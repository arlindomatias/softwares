// src/renderer/components/XmlTreeView.tsx
// Renders a contract XmlNode tree as nested accessible lists. Every node
// name, attribute, and text value is escaped React text; no HTML parsing or
// dangerouslySetInnerHTML is used anywhere.

import type { XmlNode } from '../../shared/parser';

function attributesText(node: XmlNode): string {
  return Object.entries(node.attributes)
    .map(([name, value]) => `${name}="${value}"`)
    .join(' ');
}

function TreeNode({ node }: { node: XmlNode }): JSX.Element {
  const attrs = attributesText(node);
  return (
    <li role="treeitem" aria-label={node.name}>
      <span className="xml-node-name">{node.name}</span>
      {attrs && <span className="xml-node-attrs"> {attrs}</span>}
      {node.text && <span className="xml-node-text"> {node.text}</span>}
      {node.children.length > 0 && (
        <ul role="group">
          {node.children.map((child, index) => (
            <TreeNode key={`${child.name}-${index}`} node={child} />
          ))}
        </ul>
      )}
    </li>
  );
}

interface XmlTreeViewProps {
  root: XmlNode;
}

export function XmlTreeView({ root }: XmlTreeViewProps): JSX.Element {
  return (
    <div className="xml-tree">
      <ul role="tree" aria-label={`XML root ${root.name}`}>
        <TreeNode node={root} />
      </ul>
    </div>
  );
}

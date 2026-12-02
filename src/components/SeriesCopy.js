import Link from 'next/link';

function Inline({ text }) {
  return String(text).split(/(\*\*[^*]+\*\*|`[^`]+`|\[[^\]]+\]\([^\s)]+\))/g).map((part, i) => {
    if (part.startsWith('**')) return <strong key={i}>{part.slice(2, -2)}</strong>;
    if (part.startsWith('`')) return <code key={i}>{part.slice(1, -1)}</code>;
    const link = part.match(/^\[([^\]]+)\]\(([^)]+)\)$/);
    if (link && (link[2].startsWith('/') || link[2].startsWith('https://'))) {
      return link[2].startsWith('/') ? <Link key={i} href={link[2]}>{link[1]}</Link>
        : <a key={i} href={link[2]} rel="noopener noreferrer">{link[1]}</a>;
    }
    return part;
  });
}

export default function SeriesCopy({ blocks }) {
  return blocks.map((block, i) => {
    if (block.type === 'heading') {
      const Tag = `h${Math.max(2, block.level)}`;
      return <Tag key={i}><Inline text={block.text} /></Tag>;
    }
    if (block.type === 'table') return <div key={i} className="table-wrapper"><table className="table">
      <thead><tr>{block.rows[0].map((cell, c) => <th key={c}><Inline text={cell} /></th>)}</tr></thead>
      <tbody>{block.rows.slice(1).map((row, r) => <tr key={r}>{row.map((cell, c) => <td key={c}><Inline text={cell} /></td>)}</tr>)}</tbody>
    </table></div>;
    if (block.type === 'list') return <ul key={i}>{block.items.map((item, c) => <li key={c}><Inline text={item} /></li>)}</ul>;
    return <p key={i}><Inline text={block.text} /></p>;
  });
}

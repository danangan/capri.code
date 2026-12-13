import { deleteChats, listChats } from '@/api'
import { RelativeTime } from '@/components/common/RelativeTime'
import { HistoryList, type FilterSelect } from '@/components/history/HistoryList'

const SELECTS: FilterSelect[] = [
  {
    name: 'has_repo',
    label: 'Repository',
    options: [
      { value: '', label: 'All chats' },
      { value: 'true', label: 'With a repository' },
      { value: 'false', label: 'Without a repository' },
    ],
  },
]

export function ChatHistory({ onDeleted }: { onDeleted: () => void }) {
  return (
    <HistoryList
      section="chat"
      title="Chat history"
      emptyText="No chats yet."
      searchLabel="Search chats"
      selects={SELECTS}
      fetchPage={listChats}
      getName={(chat) => chat.title}
      deleteItems={deleteChats}
      deleteDescription="This can't be undone. Replies in progress stop, and the chats' sandbox VMs and files are deleted. Any branches or pull requests they created will stay as is."
      onDeleted={onDeleted}
      renderItem={(chat) => (
        <>
          <span className="truncate text-sm font-medium">{chat.title}</span>
          {chat.preview && (
            <p className="text-muted-foreground truncate text-sm">{chat.preview.replace(/\s+/g, ' ')}</p>
          )}
          <span className="text-muted-foreground truncate text-xs">
            {chat.repo && `${chat.repo} · `}
            <RelativeTime value={chat.updated_at} />
          </span>
        </>
      )}
    />
  )
}

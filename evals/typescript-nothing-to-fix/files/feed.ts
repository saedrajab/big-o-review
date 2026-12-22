import { prisma } from "./db";

const PAGE_SIZE = 50;

export async function loadFeed(readerId: string, cursor?: string) {
  const posts = await prisma.post.findMany({
    where: { followers: { some: { id: readerId } } },
    orderBy: { id: "desc" },
    take: PAGE_SIZE,
    ...(cursor ? { cursor: { id: cursor }, skip: 1 } : {}),
    include: { author: true },
  });
  const liked = await prisma.like.findMany({
    where: { readerId, postId: { in: posts.map((p) => p.id) } },
  });
  const likedIds = new Set(liked.map((l) => l.postId));
  return posts.map((post) => ({ ...post, liked: likedIds.has(post.id) }));
}

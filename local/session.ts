// One OS user per loopback workspace. Never forward a filesystem identity as a Blizzard token.
export const NextResponse=Response;
export const cookies=async()=>new Map();
export async function auth(){
  return {battleNetAccessToken:"vidarr-local",farmAccount:"vidarr-local"};
}

#!/usr/bin/env python3
# -*- coding: utf-8 -*-
# 蓝奏云直链解析工具（本地命令行版）
# 由 PHP 接口 Lanzou v1.2.95 改写而来。
#
# 用法示例：
#   解析直链（输出 JSON）:      python lanzou_down.py "https://www.lanzoux.com/iXXXXXX"
#   带密码解析:               python lanzou_down.py "https://.../iXXXXXX" -p 1234
#   直接下载文件:             python lanzou_down.py "https://.../iXXXXXX" --download
#   下载并指定保存路径:        python lanzou_down.py "https://.../iXXXXXX" -d -o ./file.zip

import argparse
import json
import random
import re
import sys

import requests

# 默认 UA
USER_AGENT = ('Mozilla/5.0 (Windows NT 10.0; Win64; x64) '
              'AppleWebKit/537.36 (KHTML, like Gecko) '
              'Chrome/72.0.3626.121 Safari/537.36')

BASE = 'https://www.lanzoue.com'
AJAX = 'https://www.lanzoue.com/ajaxm.php'

try:
    requests.packages.urllib3.disable_warnings()
except Exception:
    pass


def rand_ip():
    # 随机伪造的 X-Forwarded-For / CLIENT-IP
    ip1 = random.choice(
        ['218', '218', '66', '66', '218', '218', '60', '60', '202', '204',
         '66', '66', '66', '59', '61', '60', '222', '221', '66', '59',
         '60', '60', '66', '218', '218', '62', '63', '64', '66', '66',
         '122', '211'])
    ip2 = round(random.randint(600000, 2550000) / 10000)
    ip3 = round(random.randint(600000, 2550000) / 10000)
    ip4 = round(random.randint(600000, 2550000) / 10000)
    return '{}.{}.{}.{}'.format(ip1, ip2, ip3, ip4)


def spoof_headers():
    return {
        'X-FORWARDED-FOR': rand_ip(),
        'CLIENT-IP': rand_ip(),
    }


def new_session():
    s = requests.Session()
    s.headers.update({'User-Agent': USER_AGENT})
    s.headers.update(spoof_headers())
    return s


class LanzouError(Exception):
    pass


def normalize_url(url):
    # 把用户传入的链接规范到 https://www.lanzoue.com/{path}
    if '.com/' not in url:
        raise LanzouError('无效的蓝奏云链接')
    tail = url.split('.com/', 1)[1]
    return BASE + '/' + tail


def curl_get(session, url, referer=None):
    headers = spoof_headers()
    if referer:
        headers['Referer'] = referer
    r = session.get(url, headers=headers, allow_redirects=True,
                    verify=False, timeout=15)
    return r.text


def curl_post(session, data, url, referer=None):
    headers = spoof_headers()
    if referer:
        headers['Referer'] = referer
    r = session.post(url, data=data, headers=headers,
                     verify=False, timeout=15)
    return r.text


def resolve_redirect(session, url):
    # 请求 downUrl1，返回最终跳转地址；失败则返回空串
    headers = {
        'Accept': ('text/html,application/xhtml+xml,application/xml;q=0.9,'
                   'image/webp,image/apng,*/*;q=0.8'),
        'Accept-Language': 'zh-CN,zh;q=0.9',
        'Cache-Control': 'no-cache',
        'Upgrade-Insecure-Requests': '1',
        'User-Agent': USER_AGENT,
        'Referer': 'https://developer.lanzoug.com',
        'X-FORWARDED-FOR': rand_ip(),
        'CLIENT-IP': rand_ip(),
    }
    cookies = {'down_ip': '1'}
    try:
        r = session.get(url, headers=headers, cookies=cookies,
                        allow_redirects=False, verify=False, timeout=10)
        loc = r.headers.get('Location', '')
        if not loc:
            r2 = session.get(url, headers=headers, cookies=cookies,
                             allow_redirects=True, verify=False, timeout=10)
            loc = r2.url if r2.url != url else ''
        return loc
    except requests.RequestException:
        return ''


def first_match(pattern, text, flags=0):
    m = re.search(pattern, text, flags)
    return m.group(1) if m else None


def parse_link(url, pwd=''):
    session = new_session()
    real_url = normalize_url(url)

    soft_info = curl_get(session, real_url)

    if '文件取消分享了' in soft_info:
        raise LanzouError('文件取消分享了')

    # 取文件名（多种正则回退，与 PHP 逻辑一致）
    name = first_match(
        'style="font-size: 30px;text-align: center;padding: 56px 0px 20px 0px;">(.*?)</div>',
        soft_info)
    if not name:
        name = first_match('<div class="n_box_3fn".*?>(.*?)</div>', soft_info)
    if not name:
        name = first_match("var filename = '(.*?)';", soft_info)
    if not name:
        name = first_match('div class="b"><span>(.*?)</span></div>', soft_info)

    # 取文件大小
    filesize = first_match('<div class="n_filesize".*?>大小：(.*?)</div>', soft_info)
    if not filesize:
        filesize = first_match('<span class="p7">文件大小：</span>(.*?)<br>', soft_info)

    data = None
    # 带密码的页面
    if 'function down_p(){' in soft_info:
        if not pwd:
            raise LanzouError('请输入外链密码')
        seg = re.findall("skdklds = '(.*?)';", soft_info)
        if not seg:
            raise LanzouError('解析 sign 失败（带密码页）')
        post_data = {'action': 'downprocess', 'sign': seg[0], 'p': pwd}
        resp = curl_post(session, post_data, AJAX, referer=real_url)
        data = json.loads(resp)
        name = data.get('inf', name)
    else:
        # 不带密码：找 iframe
        link = first_match('<iframe.*?name="[\\s\\S]*?"\\ssrc="/(.*?)"', soft_info)
        ifurl = BASE + '/' + (link or '')
        soft_info2 = curl_get(session, ifurl, referer=real_url)
        seg = re.findall("'sign':'(.*?)'", soft_info2)
        if not seg:
            raise LanzouError('解析 sign 失败')
        post_data = {'action': 'downprocess', 'signs': '?ctdf', 'sign': seg[0]}
        resp = curl_post(session, post_data, AJAX, referer=ifurl)
        data = json.loads(resp)

    if data.get('zt') != 1:
        raise LanzouError(data.get('inf', '解析失败'))

    down_url_1 = data['dom'] + '/file/' + data['url']
    down_url_2 = resolve_redirect(session, down_url_1)
    down_url = down_url_2 if down_url_2 else down_url_1

    return {
        'code': 200,
        'msg': '解析成功',
        'name': name or '',
        'filesize': filesize or '',
        'downUrl': down_url,
    }


def download(url, out):
    session = new_session()
    headers = {'User-Agent': USER_AGENT}
    with session.get(url, headers=headers, stream=True,
                     verify=False, timeout=60) as r:
        r.raise_for_status()
        total = 0
        with open(out, 'wb') as f:
            for chunk in r.iter_content(chunk_size=8192):
                if chunk:
                    f.write(chunk)
                    total += len(chunk)
    return total


def main():
    parser = argparse.ArgumentParser(
        description='蓝奏云直链解析 / 下载 命令行工具')
    parser.add_argument('url', help='蓝奏云分享链接')
    parser.add_argument('-p', '--pwd', default='', help='外链密码（如有）')
    parser.add_argument('-d', '--download', action='store_true',
                        help='直接下载文件而非仅解析')
    parser.add_argument('-o', '--output', default='',
                        help='下载保存路径（配合 --download 使用）')
    args = parser.parse_args()

    try:
        result = parse_link(args.url, args.pwd)
    except LanzouError as e:
        print(json.dumps({'code': 400, 'msg': str(e)},
                         ensure_ascii=False, indent=2))
        sys.exit(1)
    except requests.RequestException as e:
        print(json.dumps({'code': 500, 'msg': '网络请求失败：' + str(e)},
                         ensure_ascii=False, indent=2))
        sys.exit(1)

    if not args.download:
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return

    out = args.output or result.get('name') or 'download.bin'
    try:
        size = download(result['downUrl'], out)
        print(json.dumps({'code': 200, 'msg': '下载完成',
                          'file': out, 'size': size},
                         ensure_ascii=False, indent=2))
    except requests.RequestException as e:
        print(json.dumps({'code': 500, 'msg': '下载失败：' + str(e)},
                         ensure_ascii=False, indent=2))
        sys.exit(1)


if __name__ == '__main__':
    main()

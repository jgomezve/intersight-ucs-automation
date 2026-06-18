#version=RHEL10
# Use text mode install
text
# Install from network (vMedia mapped by Intersight)
cdrom
# Keyboard layouts
keyboard --xlayouts='us'
# System language
lang en_US.UTF-8

DISKIDPLACEHOLDER

# Network information - Using Intersight Go template placeholders
{{ if eq .IpConfigType "static" }}
{{ if eq .IpVersion "IPv4" }}
network --bootproto=static --device={{ .NetworkDevice }} --ip={{ .IpV4ConfigIpAddress }} --netmask={{ .IpV4ConfigNetmask }} --gateway={{ .IpV4ConfigGateway }} --nameserver={{ .NameServer }} --activate
{{ else }}
network --bootproto=static --device={{ .NetworkDevice }} --ipv6={{ .IpV6ConfigIpAddress }}/{{ .IpV6ConfigPrefix }} --ipv6gateway={{ .IpV6ConfigGateway }} --nameserver={{ .NameServer }} --activate
{{ end }}
{{ else }}
network --bootproto=dhcp --device={{ .NetworkDevice }} --activate
{{ end }}
network --hostname={{ .Hostname }}

# Root password - Intersight placeholder
#rootpw --iscrypted {{ .RootPassword }}
rootpw {{ .RootPassword }}

# Local admin user
user --name={{ .LocalUser }} --groups=wheel --password={{ .LocalPassword }} --plaintext

# System timezone
timezone America/New_York --utc
# Firewall
firewall --enabled --ssh
# SELinux
selinux --enforcing
# Do not configure the X Window System
skipx
# System bootloader configuration
bootloader --append="crashkernel=auto" --location=mbr
# Disk partitioning - explicit targeting (NO DISKIDPLACEHOLDER)
ignoredisk --only-use=sda
clearpart --all --initlabel --drives=sda
autopart --type=lvm

# Reboot after installation
reboot

# Accept EULA
eula --agreed
# Disable Initial Setup
firstboot --disable

%packages
@^minimal-environment
kexec-tools
chrony
%end

%post --log=/root/ks-post.log
# NTP configuration
systemctl enable chronyd
cat > /etc/chrony.conf << EOF
pool 2.rhel.pool.ntp.org iburst
driftfile /var/lib/chrony/drift
makestep 1.0 3
rtcsync
EOF
%end

%post --nochroot --log=/root/ks-post.log
# Signal OS install completion to Intersight
OS_INSTALL_COMPLETED_STATUS_PLACEHOLDER
%end